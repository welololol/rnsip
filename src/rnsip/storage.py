import os
import struct
import RNS
import time
import stat
from .server_settings import ServerSettings
from .const import *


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
    os.makedirs(config_path(), exist_ok=True)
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
    if identity_bytes == None:
        identity = RNS.Identity()
        print(f"{config_path()}/rnsip-identity")
        identity.to_file(f"{config_path()}/rnsip-identity")
    else:
        identity = RNS.Identity.from_bytes(identity_bytes)

    return identity


def time_formatting(seconds):
    if seconds < 99:
        return f"{int(seconds)} seconds ago"
    elif seconds < 5400:
        return f"{int(seconds / 60)} minutes ago"
    elif seconds < 345600:
        return f"{int(seconds / 3600)} hours ago"
    else:
        return f"{int(seconds / 86400)} days ago"
