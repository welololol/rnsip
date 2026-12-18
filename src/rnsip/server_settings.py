import argparse
import os
import sys
import time
from socketserver import TCPServer
from argparse import Namespace

from .connection import ConnectionSpeeds
from .chokes import FilterChoke
from .utility import *
from .const import *


class Filter:
    def __init__(
        self,
        host_filter,
        connection_speed,
        inverse,
        connect,
        udp_associate,
        bind,
        port_filter,
        socks_proxy,
    ):
        self.host_filter = host_filter
        self.connection_speed = connection_speed
        self.inverse = inverse
        self.connect = connect
        self.udp_associate = udp_associate
        self.bind = bind
        self.port_filter = port_filter
        self._socks_proxy = socks_proxy

    @classmethod
    def from_args(cls, args):
        connection_speed = ConnectionSpeeds(args.upspeed, args.downspeed)
        split = args.hostname.rsplit(":", 1)
        if len(split) == 2:
            host_filter = HostType.from_str(split[0])
            port_filter = PortFilter.from_str(split[1])
        else:
            if split[0].isdigit():
                host_filter = HostType(ATYP_IPV4, "127.0.0.1")
                port_filter = PortFilter.from_str(split[0])
            else:
                host_filter = HostType.from_str(split[0])
                port_filter = PortFilter(FILTER_FLAG_PORT_ALL, None)

        inverse = False
        connect = True
        bind = False
        udp_associate = False
        return cls(
            host_filter,
            connection_speed,
            inverse,
            connect,
            bind,
            udp_associate,
            port_filter,
            args.proxy,
        )

    def print(self, number="?"):
        flags = []
        if self.connect:
            flags.append("TCP Connect")
        if self.udp_associate:
            flags.append("UDP Associate")
        print(f"    Filter [{number}]:")
        print(f"        Host: {str(self.host_filter)}{str(self.port_filter)}")
        print(f"        Speeds: {str(self.connection_speed)}")
        print(f"        Flags: [{','.join(flags)}]")

    # print(f"        Host: {str(self.connection)}");

    def to_bytes(self):
        flag_byte = 0b0000000
        if self.inverse:
            flag_byte |= FILTER_FLAG_INVERSE
        if self.connect:
            flag_byte |= FILTER_FLAG_CONNECT
        if self.connection_speed != None:
            flag_byte |= FILTER_FLAG_STATE_SPEEDS

        flag_byte |= self.port_filter.type

        temp = bytearray([])
        temp.extend(self.host_filter.write())
        temp.extend(bytes([flag_byte]))
        temp.extend(self.port_filter.write())

        if self.connection_speed != None:
            temp.extend(self.connection_speed.write())

        # temp  = bytearray(struct.pack("!ll", self.upspeed, self.downspeed))
        # temp.extend(self.connection.write());
        return temp

    @classmethod
    def read(cls, byte_wrapper: DataWrapper, atyp=None):
        host_filter = HostType.read(byte_wrapper, atyp=atyp)
        if host_filter == None:
            return None
        flag_byte = byte_wrapper.read_exact(1)[0]
        port_filter = PortFilter.read(byte_wrapper, FILTER_PORT_BITS & flag_byte)
        inverse = FILTER_FLAG_INVERSE & flag_byte > 0
        connect = FILTER_FLAG_CONNECT & flag_byte > 0
        bind = FILTER_FLAG_BIND & flag_byte > 0
        udp_associate = FILTER_FLAG_UDP_ASSOCIATE & flag_byte > 0

        if FILTER_FLAG_STATE_SPEEDS & flag_byte > 0:
            connection_speed = ConnectionSpeeds.read(byte_wrapper)

        return cls(
            host_filter,
            connection_speed,
            inverse,
            connect,
            bind,
            udp_associate,
            port_filter,
            None,
        )

    def is_hit(self, ipv4, ipv6, hostname, port, method):
        if (
            (method == CMD_CONNECT) & self.connect
            | (method == CMD_BIND) & self.bind
            | (method == CMD_UDP_ASSOCIATE)
            | self.udp_associate
        ):
            port_accepted = self.port_filter.filter(port)
            host_accepted = self.host_filter.filter(ipv4, ipv6, hostname)
            return port_accepted and host_accepted

        return False


class ServerSettings:
    # any arguements we don't transmit through announcements has an underscore. such as the password itself.
    @classmethod
    def parse_args(self, initial_args, additional_args):
        self = self()
        self._announcement_rate = initial_args.announcement_rate
        self.name = initial_args.name
        self.description = initial_args.description
        # self.requires_identity = initial_args.requires_identity
        self._password = initial_args.password
        self._dns_lookup = not initial_args.no_dns_lookup
        self._hidden = not initial_args.hidden

        self._allowed_identities = []
        for identity_string in initial_args.allow_identity:
            hash = string_to_hash(identity_string)
            if hash != None:
                self._allowed_identities.append(hash)

        self._identity = optional_identity_from_file(initial_args.identity)
        # self._identity = get_default_identity()

        self.options = []
        self.filters = []
        parser = argparse.ArgumentParser(prog="client")
        subparsers = parser.add_subparsers(help="idk what", dest="option")

        allow = subparsers.add_parser("allow")
        allow.add_argument("hostname")
        allow.add_argument("--upspeed", help="bar help", type=int)
        allow.add_argument("--downspeed", help="bar help", type=int)
        allow.add_argument("--proxy", help="bar help", default=None)
        allow.add_argument("--tcp", help="default")
        allow.add_argument("--udp", help="default")

        nomadnet = subparsers.add_parser("nomadnet")
        nomadnet.add_argument("nomadnet_destination")

        lxmf = subparsers.add_parser("lxmf")
        lxmf.add_argument("lxmf_destination")

        rolling_upspeed = 100000
        rolling_downspeed = 100000

        option_arg_list = []
        for arg in additional_args:
            if arg == "allow" or arg == "lxmf" or arg == "nomadnet":
                option_arg_list.append([])
            option_arg_list[-1].append(arg)

        for option_args in option_arg_list:
            options, additional_args = parser.parse_known_args(option_args)
            if options.option == "allow":
                rolling_upspeed = options.upspeed or rolling_upspeed
                rolling_downspeed = options.downspeed or rolling_downspeed
                options.upspeed = rolling_upspeed
                options.downspeed = rolling_downspeed
                self.filters.append(Filter.from_args(options))
            else:
                option = generic_option_from_args(options)
                option.print()
                self.options.append(option)
                # print(f"invalid settings {additional_args} {options}")
                # raise Exception
        self.create_filter_chokes()

        return self

    def create_filter_chokes(self):
        self._filter_chokes = []
        for filter in self.filters:
            self._filter_chokes.append(FilterChoke(filter))

    def to_bytes(self):
        b = bytearray()

        # services like rmap.world check for pascal strings as the first thing, so we do this so they can get the name properly. even if the rest of the thing is in binary
        # will silently trim the strings if they are above 256 characters but who cares really
        b.extend(struct.pack("!B", min(len(self.name), 255)))
        b.extend(self.name.encode("utf-8")[:256])

        ## least significant 3 bits are for version, which is 0 for now
        # Most siginificant is for if you need to identify yourself
        flag_byte = 0x00
        # if self.requires_identity:
        # flag_byte |= ANN_FLAG_REQUIRE_IDENTITY

        b.extend(bytes([flag_byte]))

        b.extend(struct.pack("!B", min(len(self.description), 255)))
        b.extend(self.description.encode("utf-8")[:256])

        for filter in self.filters:
            b.extend(filter.to_bytes())
        for option in self.options:
            b.extend(option.to_bytes())
        return b

    @classmethod
    def read(cls, byte_wrapper: DataWrapper):
        self = cls()
        # strings are dynamic so we have to do some funky stuff here
        name_size = struct.unpack("!B", byte_wrapper.read_exact(1))[0]
        self.name = byte_wrapper.read_exact(name_size).decode("utf-8")

        flag_byte = struct.unpack("!B", byte_wrapper.read_exact(1))[0]
        # self.requires_identity = flag_byte & ANN_FLAG_REQUIRE_IDENTITY > 0

        desc_size = struct.unpack("!B", byte_wrapper.read_exact(1))[0]
        self.description = byte_wrapper.read_exact(desc_size).decode("utf-8")

        self.filters = []
        self.options = []
        while byte_wrapper.bytes_left() != 0:
            atyp = struct.unpack("!B", byte_wrapper.read_exact(1))[0]
            if atyp < 16:
                filter = Filter.read(byte_wrapper, atyp)
                if filter == None:
                    break
                else:
                    self.filters.append(filter)
            else:
                other = generic_option_from_stream(byte_wrapper, atyp)
                if other == None:
                    break
                else:
                    self.options.append(other)

        self.create_filter_chokes()

        return self

    def print(self, owner):
        print(f"Socks Server: {owner}:")
        print(f"    Name: {self.name}")
        print(f"    Description: {self.description}")
        flags = []
        # if self.requires_identity:
        # flags.append("Requires Identity")
        print(f"    Flags: [{','.join(flags)}]")
        for i, option in enumerate(self.filters):
            option.print(number=(i + 1))
        for i, option in enumerate(self.options):
            option.print(number=(i + 1))


class Option:
    pass


class LXMFOption(Option):
    atyp = ATYP_LXMF
    name = "lxmf"

    def __init__(self, lxmf):  # LXMF represented just by the byte hash
        self.LXMF = lxmf

    @classmethod
    def read(cls, stream):
        return cls(stream.read_exact(16))

    @classmethod
    def from_args(cls, args):
        return cls(string_to_hash(args.lxmf_destination))

    def to_bytes(self):
        bytes = bytearray([])
        bytes.extend(struct.pack("!B", self.atyp))
        bytes.extend(self.LXMF)
        return bytes

    def print(self, number="?"):
        print(f"    [{number}]: LXMF: {RNS.prettyhexrep(self.LXMF)}")


class NomadnetOption(Option):
    atyp = ATYP_NOMADNET
    name = "nomadnet"

    def __init__(self, lxmf):  # nomadnet represented just by the byte hash
        self.nomadnet = lxmf

    @classmethod
    def read(cls, stream):
        return cls(stream.read_exact(16))

    @classmethod
    def from_args(cls, args):
        return cls(string_to_hash(args.nomadnet_destination))

    def to_bytes(self):
        bytes = bytearray([])
        bytes.extend(struct.pack("!B", self.atyp))
        bytes.extend(self.nomadnet)
        return bytes

    def print(self, number="?"):
        print(f"    [{number}]: nomadnet: {RNS.prettyhexrep(self.nomadnet)}")


OPTIONS = [LXMFOption, NomadnetOption]


def generic_option_from_args(args):
    for option_class in OPTIONS:
        if option_class.name == args.option:
            return option_class.from_args(args)
    print("invalid option")
    raise Exception


def generic_option_from_stream(stream, atyp):
    for option_class in OPTIONS:
        if option_class.atyp == atyp:
            return option_class.read(stream)
    print("invalid option")
    raise Exception
