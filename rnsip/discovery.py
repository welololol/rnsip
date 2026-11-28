import argparse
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

        options = parser.parse_args(extra_args)
        handler = AnnouncementHandler()
        if options.option == "listen":
            RNS.Transport.register_announce_handler(handler)
        elif options.option == "print":
            handler.print_cache()
        else:
            print("Invalid discovery option")


class AnnouncementHandler:
    def __init__(self):
        self.aspect_filter = f"{APP_NAME}.{SOCKS_ASPECT}"
        # self.aspect_filter = None

    def print_cache(self):
        for destination_hash, entry in list(RNS.Identity.known_destinations.items()):
            identity = RNS.Identity.recall(destination_hash, _no_use=True)
            socks_destination = RNS.Destination.hash_from_name_and_identity(
                f"{APP_NAME}.{SOCKS_ASPECT}", identity
            )
            # print(

            if identity and socks_destination == destination_hash:
                self.print_identifier(destination_hash, entry[3])

    def print_identifier(self, destination_hash, app_data):
        # print(app_data)
        if app_data:
            app_data = bytearray(app_data)
            app_data.extend(bytes([0x00]))
            try:

                def read_buffer(n):
                    if n > len(app_data):
                        raise Exception
                    data = bytes(app_data[:n])
                    del app_data[:n]
                    return data

                a = ServerSettings.from_bytes(read_buffer)
                a.print(RNS.prettyhexrep(destination_hash))
            except Exception:
                print(
                    f"{RNS.prettyhexrep(destination_hash)} is a server but it's app data is invaldi"
                )

    def received_announce(self, destination_hash, announced_identity, app_data):
        self.print_identifier(destination_hash, app_data)
