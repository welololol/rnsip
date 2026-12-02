from server_settings import ServerSettings
import os
import struct
import RNS
import time
import stat
from const import *


# Took half of this code from partyline tbh cause I don't know and don't want to know shit about saving
# and it seems to do that perfectly fine so I'm just taking the code (It's unlicence anyways)
# something something standing on the shoulders of giants + being lazy
def read_file_binary(name):
    path = f"{config_path()}/{name}"
    try:
        with open(path, "rb") as file:
            return file.read()
    except (OSError, ValueError):
        return None


def write_file_binary(name, data, mode=None):
    path = f"{config_path()}/{name}"
    if mode is None:
        try:
            mode = stat.S_IMODE(os.stat(path).st_mode)
        except OSError:
            mode = 0o600
    temporary_path = path + ".tmp"
    descriptor = os.open(temporary_path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(descriptor, "wb") as output:
        os.chmod(temporary_path, mode)
        output.write(data)
    os.replace(temporary_path, path)


def config_path():
    return os.path.expanduser(CONFIG_DIR)


def make_config_dir():
    os.makedirs(config_path(), exist_ok=True)


def get_default_identity():
    make_config_dir()
    identity_bytes = read_file_binary("rnsip-identity")
    print(identity_bytes)
    if identity_bytes == None:
        identity = RNS.Identity()
        print(f"{config_path()}/rnsip-identity")
        identity.to_file(f"{config_path()}/rnsip-identity")
    else:
        identity = RNS.Identity.from_bytes(identity_bytes)

    return identity


class PastAnnouncement:
    # They are stored as a [(DestinationHash as bytes, Timestamp Last Heard as a double, settings)]
    def __init__(self, destination, timestamp, settings):
        self.destination = destination
        self.timestamp = timestamp
        self.settings = settings

    @classmethod
    def from_appdata(cls, destination_bytes, timestamp, app_data):
        def read_buffer(n):
            if n > len(app_data):
                raise Exception
            cut = bytes(app_data[:n])
            del app_data[:n]
            return cut

        try:
            settings = ServerSettings.from_bytes(read_buffer)
            return cls(destination_bytes, timestamp, settings)
        except Exception:
            return None

    @classmethod
    def from_bytes(cls, read_buffer):
        destination_bytes = read_buffer(16)
        timestamp = struct.unpack("!d", read_buffer(8))[0]
        settings = ServerSettings.from_bytes(read_buffer)
        print(destination_bytes, timestamp, settings)
        return cls(destination_bytes, timestamp, settings)

    def to_bytes(self):
        data = bytearray([])
        data.extend(self.destination)
        data.extend(struct.pack("!d", self.timestamp))
        data.extend(self.settings.to_bytes())
        data.extend(bytes([0x00]))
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
            self.announcements = self.from_bytes(bytearray(data))

    def add_to_list(self, past_announcement):
        print("adding new", past_announcement)
        for i, existing_announcement in enumerate(self.announcements):
            if existing_announcement.destination == past_announcement.destination:
                if existing_announcement.timestamp >= past_announcement.timestamp:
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

    def print(self):
        for past_announcement in self.announcements:
            past_announcement.print()

    def to_bytes(self):
        data = bytearray([])
        data.extend(bytes([0x00]))

        for past_announce in self.announcements:
            data.extend(past_announce.to_bytes())

        return data

    def save(self):
        write_file_binary("announcement-storage", self.to_bytes())

    def from_bytes(self, data):
        announcements = []

        def read_buffer(n):
            if n > len(data):
                raise Exception

            cut = bytes(data[:n])
            del data[:n]
            return cut

        version = read_buffer(1)
        # print(version)
        if version != bytes([0x00]):
            return announcements

        # could probably silently fail.
        while len(data) != 0:
            ann = PastAnnouncement.from_bytes(read_buffer)
            announcements.append(ann)

        return announcements


def time_formatting(seconds):
    if seconds < 99:
        return f"{int(seconds)} seconds ago"
    elif seconds < 5400:
        return f"{int(seconds / 60)} minutes ago"
    elif seconds < 345600:
        return f"{int(seconds / 3600)} hours ago"
    else:
        return f"{int(seconds / 86400)} days ago"
