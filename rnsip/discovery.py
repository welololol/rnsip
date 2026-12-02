from storage import AnnouncementStorage, PastAnnouncement
import argparse
import math
import time
import threading
import RNS
from const import APP_NAME, SOCKS_ASPECT
from server_settings import ServerSettings


class Discovery:
    def __init__(self, namespace, extra_args):
        # print("discovery enabled")

        parser = argparse.ArgumentParser(prog="client")
        subparsers = parser.add_subparsers(help="idk what", dest="option")

        _listener = subparsers.add_parser("listen")
        _printer = subparsers.add_parser("print")

        announcement_storage = AnnouncementStorage()
        # self.add_from_cache(announcement_storage)
        # announcement_storage.print()
        options = parser.parse_args(extra_args)
        if options.option == "listen":
            handler = AnnouncementHandler(announcement_storage)
            RNS.Reticulum.get_instance().wants_destination_type(
                f"{APP_NAME}.{SOCKS_ASPECT}"
            )
            RNS.Transport.register_announce_handler(handler)
            while True:
                time.sleep(1000)  # so the whole thing doesn't exit
        elif options.option == "print":
            announcement_storage.print()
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
                app_data.extend(bytes([0x00]))
                past_announcement = PastAnnouncement.from_appdata(
                    destination_hash, entry[0], app_data
                )
                print("thign", destination_hash, entry[0], entry[3], past_announcement)
                if past_announcement != None:
                    announcement_storage.add_to_list(past_announcement)


class AnnouncementHandler:
    def __init__(self, storage):
        self.aspect_filter = f"{APP_NAME}.{SOCKS_ASPECT}"
        self.storage = storage
        # self.aspect_filter = None

    # def print_identifier(self, destination_hash, app_data, timestamp=None):
    #     # print(app_data)
    #     if app_data:
    #         app_data = bytearray(app_data)
    #         app_data.extend(bytes([0x00]))

    #         if timestamp != None:
    #             ago = time.time() - timestamp
    #             time_string = time_formatting(ago)
    #         else:
    #             time_string = ""
    #         try:

    #             def read_buffer(n):
    #                 if n > len(app_data):
    #                     raise Exception
    #                 data = bytes(app_data[:n])
    #                 del app_data[:n]
    #                 return data

    #             a = ServerSettings.from_bytes(read_buffer)

    #             a.print(f"{RNS.prettyhexrep(destination_hash)} {time_string} ")
    #         except Exception:
    #             print(
    #                 f"{RNS.prettyhexrep(destination_hash)} {time_string} is a server but it's app data is invalid"
    #             )

    def received_announce(self, destination_hash, announced_identity, app_data):
        print(f"received {destination_hash} data: {app_data}")
        if app_data:
            app_data = bytearray(app_data)
            app_data.extend(bytes([0x00]))
            ann = PastAnnouncement.from_appdata(destination_hash, time.time(), app_data)
            if ann:
                ann.print()
                self.storage.add_to_list(ann)
