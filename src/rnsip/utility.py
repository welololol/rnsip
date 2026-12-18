import re
import os
import ipaddress
import threading
import struct
import socket
import RNS

from .read_parser import DataWrapper
from .const import *

class HostType:
    def __init__(self, atyp, hostname):
        self.atyp = atyp
        self.hostname = hostname  # a string btw

    @classmethod
    def read(cls, byte_wrapper: DataWrapper, cannonise=False, atyp=None):
        if atyp == None:
            atyp = struct.unpack("!B", byte_wrapper.read_exact(1))[0]

        if atyp == ATYP_EXIT:
            return None
        elif atyp == ATYP_IPV4:  ## ipv4 host
            hostname = socket.inet_ntoa(byte_wrapper.read_exact(4))
        elif atyp == ATYP_ALL:
            hostname = "all"
        elif atyp == ATYP_PUBLIC:
            hostname = "public"
        elif atyp == ATYP_DOMAINNAME:  ## hostname host
            host_size = struct.unpack("!B", byte_wrapper.read_exact(1))[0]
            data = byte_wrapper.read_exact(host_size)
            hostname = data.decode("utf-8")
        elif atyp == ATYP_IPV6:  # ipv6 host
            hostname = socket.inet_ntop(socket.AF_INET6, byte_wrapper.read_exact(16))
        else:
            print("invalid for some reason")
            # while True:
            # pass
            # print(read_func(1))

        return cls(atyp, hostname)

    @classmethod
    def from_str(cls, host):
        if host == "all":
            return cls(ATYP_ALL, "all")
        elif host == "public":
            return cls(ATYP_PUBLIC, "public")
        elif host == "localhost":
            return cls(ATYP_IPV4, "127.0.0.1")
        else:
            try:
                ip = ipaddress.ip_address(host)
                if ip.version == 4:
                    return cls(ATYP_IPV4, ip.compressed)
                else:
                    return cls(ATYP_IPV6, ip.compressed)

            except:
                return cls(ATYP_DOMAINNAME, host)

    def __str__(self):
        return self.hostname

    def write(self):
        b = bytearray([self.atyp])
        if self.atyp == ATYP_EXIT or self.atyp == ATYP_ALL or self.atyp == ATYP_PUBLIC:
            return b
        elif self.atyp == ATYP_IPV4:  ## ipv4 host
            b.extend(ipaddress.IPv4Address(self.hostname).packed)
        elif self.atyp == ATYP_DOMAINNAME:
            b.extend(struct.pack("!B", len(self.hostname)))
            b.extend(self.hostname.encode("utf-8"))
        elif self.atyp == ATYP_IPV6:
            b.extend(ipaddress.IPv6Address(self.hostname).packed)
        else:
            print("write function not working")
            print(b, self.atyp)
            raise Exception
        return b

    def valid_for_connect(self):
        return (
            self.atyp == ATYP_DOMAINNAME
            or self.atyp == ATYP_IPV4
            or self.atyp == ATYP_IPV6
        )

    def filter(self, ipv4, ipv6, domain):
        if self.atyp == ATYP_DOMAINNAME:
            return domain == self.hostname
        elif self.atyp == ATYP_ALL:
            return True
        elif self.atyp == ATYP_IPV4:
            return ipv4 == self.hostname
        elif self.atyp == ATYP_IPV6:
            return ipv6 == self.hostname
        elif self.atyp == ATYP_PUBLIC:
            try:
                ipv4_ad = ipaddress.ip_address(ipv4)
                if ipv4_ad.is_global:
                    return True
            except:
                pass
            try:
                ipv6_ad = ipaddress.ip_address(ipv6)
                if ipv6_ad.is_global:
                    return True
            except:
                pass
            return False
        else:
            print("nothign to filter")
            return False


class PortFilter:
    # possible types. All, Singular (includes port number), Range (two port numbers), Other (other stuff which is reserved for now)
    # type is stored as the binary for convenience

    def __str__(self):
        if self.type == FILTER_FLAG_PORT_ALL:
            return ""
        elif self.type == FILTER_FLAG_PORT_SINGULAR:
            return f":{self.ports}"

    def __init__(self, type, ports):
        # ports can be a single int, a list, range or other depending on the specifics
        self.type = type
        self.ports = ports

    @classmethod
    def from_str(cls, str):
        self = cls(FILTER_FLAG_PORT_SINGULAR, int(str))
        return self

    @classmethod
    def read(cls, byte_wrapper: DataWrapper, stated_type):
        if stated_type == FILTER_FLAG_PORT_ALL:
            return cls(stated_type, None)
        elif stated_type == FILTER_FLAG_PORT_SINGULAR:
            return cls(stated_type, struct.unpack("!H", byte_wrapper.read_exact(2))[0])
        else:
            print("uh oh")

    def write(self):
        if self.type == FILTER_FLAG_PORT_ALL:
            return bytearray([])  #
        else:
            return struct.pack("!H", self.ports)

    def filter(self, port):
        if self.type == FILTER_FLAG_PORT_ALL:
            return True
        elif self.type == FILTER_FLAG_PORT_SINGULAR:
            return self.ports == port
        else:
            return False


def string_to_hash(hash_string):
    # this is what stackoverflow told me and it's probably good enough
    hash_string = re.sub(r"[^0-9a-f]", "", hash_string)
    dest_len = (RNS.Reticulum.TRUNCATED_HASHLENGTH // 8) * 2
    if len(hash_string) != dest_len:
        raise ValueError(
            "Destination length is invalid, must be {hex} hexadecimal characters ({byte} bytes).".format(
                hex=dest_len, byte=dest_len // 2
            )
        )
    return bytes.fromhex(hash_string)


def convert_str_to_destination(destination_hexhash):
    try:
        des_bytes = string_to_hash(destination_hexhash)

        if not RNS.Transport.has_path(des_bytes):
            print("requesting path")
            RNS.Transport.request_path(des_bytes)
            RNS.Transport.await_path(des_bytes)

        server_identity = RNS.Identity.recall(des_bytes)
        return RNS.Destination(
            server_identity,
            RNS.Destination.OUT,
            RNS.Destination.SINGLE,
            APP_NAME,
            SOCKS_ASPECT,
        )
    except Exception as e:
        RNS.log("Invalid destination entered. Check your input!")
        RNS.log(str(e) + "\n")


def optional_identity_from_file(identity_file):
    if identity_file != None:
        if os.path.isfile(identity_file):
            identity = RNS.Identity.from_file(identity_file)
            if identity is None:
                raise SystemExit(f"could not read identity file {identity_file}")
            return identity
        else:
            print(identity_file)
            raise ValueError("not a valid identity path")
    else:
        return RNS.Identity()
