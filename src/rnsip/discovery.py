import argparse
import math
import time
import threading
import struct
import RNS
from .read_parser import ByteWrapper
from .storage import write_file_binary, read_file_binary, time_formatting
from .const import APP_NAME, SOCKS_ASPECT
from .server_settings import ServerSettings


class Discovery:
    def __init__(self):
        self.announcement_storage = AnnouncementStorage()
        self.add_from_cache(self.announcement_storage)
        self.handler = AnnouncementHandler(self.announcement_storage)
        RNS.Reticulum.get_instance().wants_destination_type(
            f"{APP_NAME}.{SOCKS_ASPECT}"
        )
        RNS.Transport.register_announce_handler(self.handler)

    def args(self, namespace, extra_args):
        parser = argparse.ArgumentParser(prog="client")
        subparsers = parser.add_subparsers(help="idk what", dest="option")

        _listener = subparsers.add_parser("listen")
        printer = subparsers.add_parser("print")

        printer.add_argument("--reverse", action="store_true")

        options = parser.parse_args(extra_args)
        if options.option == "listen":
            self.handler.printing = True
            print("listening for socks announcements")
            while True:
                time.sleep(1000)  # so the whole thing doesn't exit
        elif options.option == "print":
            self.announcement_storage.print(reverse=options.reverse)
        else:
            print("Invalid discovery option")

    def add_from_cache(self, announcement_storage):
        for destination_hash, entry in list(RNS.Identity.known_destinations.items()):
            identity = RNS.Identity.recall(destination_hash, _no_use=True)
            socks_destination = RNS.Destination.hash_from_name_and_identity(
                f"{APP_NAME}.{SOCKS_ASPECT}", identity
            )
            if identity and socks_destination == destination_hash and entry[3] != None:
                app_data = bytearray(entry[3])
                past_announcement = PastAnnouncement.from_appdata(
                    destination_hash, entry[0], app_data
                )
                if past_announcement != None:
                    announcement_storage.add_to_list(past_announcement)


class AnnouncementHandler:
    def __init__(self, storage):
        self.aspect_filter = f"{APP_NAME}.{SOCKS_ASPECT}"
        self.storage = storage
        self.printing = False

    def received_announce(self, destination_hash, announced_identity, app_data):
        if app_data != None:
            app_data = bytearray(app_data)
            ann = PastAnnouncement.from_appdata(destination_hash, time.time(), app_data)
            if ann:
                if self.printing:
                    ann.print()
                self.storage.add_to_list(ann)
            else:
                if self.printing:
                    print("received invalid from {destination_hash}")

class PastAnnouncement:
    # They are stored as a [(DestinationHash as bytes, Timestamp Last Heard as a double, settings)]
    def __init__(self, destination, timestamp, settings):
        self.destination = destination
        self.timestamp = timestamp
        self.settings = settings

    @classmethod
    def from_appdata(cls, destination_bytes, timestamp, app_data):
        try:
            settings = ServerSettings.read(ByteWrapper(app_data))
            return cls(destination_bytes, timestamp, settings)
        except Exception:
            return None

    @classmethod
    def read(cls, wrapper):
        destination_bytes = wrapper.read_exact(16)
        timestamp = struct.unpack("!d", wrapper.read_exact(8))[0]
        settings_size = struct.unpack("!H", wrapper.read_exact(2))[0]
        settings = ServerSettings.read(ByteWrapper(wrapper.read_exact(settings_size)))
        return cls(destination_bytes, timestamp, settings)

    def to_bytes(self):
        data = bytearray([])
        data.extend(self.destination)
        data.extend(struct.pack("!d", self.timestamp))
        ann_data = self.settings.to_bytes()
        data.extend(struct.pack("!H", len(ann_data)))
        data.extend(self.settings.to_bytes())
        return data

    def print(self):
        ago = time.time() - self.timestamp
        time_string = time_formatting(ago)
        self.settings.print(f"{RNS.prettyhexrep(self.destination)} {time_string} ")


class AnnouncementStorage:
    # first byte is just a versioning byte so if we change formatting we can discard the old stuff in the file
    # but the format is the same
    #
    # announcements are in ascending timestamp order, stale entries are on top
    def __init__(self):
        data = read_file_binary("announcement-storage")
        if data == None:
            self.announcements = []
        else:
            self.announcements = self.from_bytes(ByteWrapper(data))

    def add_to_list(self, past_announcement):
        for i, existing_announcement in enumerate(self.announcements):
            if existing_announcement.destination == past_announcement.destination:
                if existing_announcement.timestamp <= past_announcement.timestamp:
                    self.announcements.remove(existing_announcement)
                    break
                else:
                    return

        for i, existing_announcement in enumerate(self.announcements):
            if existing_announcement.timestamp >= past_announcement.timestamp:
                self.announcements.insert(i, past_announcement)
                self.save()
                return

        self.announcements.append(past_announcement)
        self.save()

    def print(self, limit=10000, reverse=False):
        list = self.announcements
        if reverse:
            list = list[limit::-1] # how the hell does indexing work
        else:
            list = list[:limit:1]

        
        for past_announcement in list:
            past_announcement.print()

    def to_bytes(self):
        data = bytearray([])
        data.extend(bytes([0x00]))

        for past_announce in self.announcements:
            data.extend(past_announce.to_bytes())

        return data

    def save(self):
        write_file_binary("announcement-storage", self.to_bytes())

    def from_bytes(self, wrapper: ByteWrapper):
        announcements = []
        version = wrapper.read_exact(1)
        # print(version)
        if version != bytes([0x00]):
            return announcements

        # could probably silently fail.
        while wrapper.bytes_left() != 0:
            ann = PastAnnouncement.read(wrapper)
            announcements.append(ann)

        return announcements


# self.storage.add_to_list(ann)
