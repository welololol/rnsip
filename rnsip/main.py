from read_parser import ByteWrapper
import RNS
from RNS.vendor import umsgpack
import os
import time
import socket
import argparse
import discovery
import socks
import client
import server
import forward
from server_settings import *
from client_settings import *
# import asyncio_socks_server


def main():
    parser = argparse.ArgumentParser(description="A reticulum ip proxy")
    parser.add_argument(
        "--configdir",
        default=None,
        help="Reticulum config directory (default ~/.reticulum)",
    )
    parser.add_argument("--identity", default=None, help="reticulum identity")
    parser.add_argument("--debug-level", default=3, help="reticulum identity")

    subparsers = parser.add_subparsers(dest="subcommand")

    parser_server = subparsers.add_parser("server")
    parser_server.add_argument("--requires-identity", action="store_true")
    parser_server.add_argument("--name", default="")
    parser_server.add_argument("--description", default="")
    parser_server.add_argument("--password", default="")
    parser_server.add_argument(
        "--announcement-rate", type=int, default=DEFAULT_ANNOUNCEMENT_RATE
    )

    parser_client = subparsers.add_parser("client")
    parser_client.add_argument("destination")
    parser_client.add_argument("--password", default="")
    parser_client.add_argument("--transmit-identity")

    parser_discovery = subparsers.add_parser("discovery")
    # parser_discovery.add_argument("idk")

    namespace, extra_args = parser.parse_known_args()
    subcommand = namespace.subcommand

    rns = RNS.Reticulum(
        configdir=namespace.configdir, loglevel=int(namespace.debug_level)
    )
    discovery_instance = discovery.Discovery()
    # threading.Thread(target=thread_printer_debug).start()
    if subcommand == "client":
        settings = ClientSettings.parse_args(namespace, extra_args)
        client_connection = client.Client(settings)
        while True:  # pause forever
            time.sleep(100)
    elif subcommand == "server":
        settings = ServerSettings.parse_args(namespace, extra_args)
        settings.print("Server")
        data = settings.to_bytes()
        # print(data)
        # set = settings.read(ByteWrapper(data))
        # print(set)
        # set.print("other")

        # new_settings = settings.from_bytes(read_buffer)
        # new_settings.print("other me")
        server_runner = server.Server(settings)
    elif subcommand == "discovery":
        discovery_instance.args(namespace, extra_args)
    else:
        print("INVALID COMMAND")

    # print(f"identity hash: {identity.hash.hex()}")


def thread_printer_debug():
    while True:
        time.sleep(3)
        for thread in threading.enumerate():
            print(thread)


# print(list(threading.enumerate())) # for debugging

if __name__ == "__main__":
    main()
