from RNS.Interfaces.UDPInterface import UDPInterface
import argparse
import time

from .connection import ConnectionType
from .connection import *
from .utility import *

class SocksOptionClient:
    def __init__(self, args):
        # self.downspeed = args.downspeed
        # self.allow-private = private
        # self.allow-localhost = localhost
        # self.allow-udp = udp
        # self.allow-tcp = tcp
        # self.allow-bind = bind
        self.socks_host = ConnectionType.from_str_and_type(args.socks_host, CMD_CONNECT)

    def print(self):
        print(f"    Socks:")
        print(f"        Socks Host: {self.socks_host}")


class ForwardOptionClient:
    type = ANN_FORWARDED

    def __init__(self, args):
        if args.udp:
            connection_type = CMD_UDP_ASSOCIATE
        else:
            connection_type = CMD_CONNECT


        self.local_connection = ConnectionType.from_str_and_type(
            args.local_host, connection_type
        )
        self.remote_connection = ConnectionType.from_str_and_type(
            args.remote_host, connection_type
        )

    def print(self):
        print(f"    Forward:")
        print(f"        Local Connection: {self.local_connection}")
        print(f"        Remote Connection: {self.local_connection}")


class ClientSettings:
    def __init__(self, destination, password, options, identity):
        self.destination = destination
        self.password = password
        self.options = options
        self.identity = identity

    @classmethod
    def parse_args(cls, initial_args, additional_args):
        destination = initial_args.destination
        password = initial_args.password

        options = []
        parser = argparse.ArgumentParser(prog="client")
        subparsers = parser.add_subparsers(help="idk what", dest="option")
        identity = optional_identity_from_file(initial_args.identity)
        print(f"using client identity: {identity}")

        socks = subparsers.add_parser("socks")
        socks.add_argument("socks_host")

        forward = subparsers.add_parser("forward")
        forward.add_argument("remote_host")
        forward.add_argument("local_host", help="bar help")
        forward.add_argument(
            "--udp", help="bar help"
        )  ## defaults to tcp if not specified

        filter_arg_list = []
        for arg in additional_args:
            if arg == "forward":
                filter_arg_list.append([])
            elif arg == "socks":
                filter_arg_list.append([])
            filter_arg_list[-1].append(arg)

        for filter_arg in filter_arg_list:
            namespace, additional_args = parser.parse_known_args(filter_arg)
            if namespace.option == "socks":
                options.append(SocksOptionClient(namespace))
            elif namespace.option == "forward":
                options.append(ForwardOptionClient(namespace))
            else:
                print(f"invalid settings {additional_args} {options}")
                raise Exception

        self = cls(destination, password, options, identity)
        return self

    def print(self):
        print(f"Client:")
        print(f"    Destination: {self.destination}")
        for option in self.options:
            option.print()
