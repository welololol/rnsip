from read_parser import EndException
from read_parser import BufferWrapper, SocketWrapper
import struct
import socket
import threading
from utility import HostType
from const import *
from read_parser import DataWrapper


class ConnectionType:
    # host:port and then udp/tcp pair.
    # host can be anythign in the host type
    def __init__(self, type, host, port):
        self.type = type
        self.host = host
        self.port = port

    @classmethod
    def read(cls, byte_wrapper: DataWrapper, cannonise=False):
        b = byte_wrapper.read_exact(3)
        connection_response = struct.unpack("!BBx", b)
        version = connection_response[
            0
        ]  ## we don't really bother too much checking this.
        type = connection_response[1]

        host = HostType.read(byte_wrapper, cannonise=cannonise)

        port = struct.unpack("!H", byte_wrapper.read_exact(2))[0]
        # print(f"Connection info: {version},{type},{host.atyp},{host.hostname}:{port}")
        return cls(type, host, port)

    @classmethod
    def from_str_and_type(cls, string, type):
        tuple = string.split(":")
        if (
            len(tuple) == 1
        ):  ## user just put in a port, so we assume they mean localhost
            port = tuple[0]
            host = "127.0.0.1"
        else:
            host = tuple[0]
            port = tuple[1]

        port = int(port)

        return cls(type, HostType.from_str(host), port)

    def write(self):
        b = bytearray([])

        b.extend(struct.pack("!BBx", SOCKS_VERSION, self.type))
        b.extend(self.host.write())

        b.extend(struct.pack("!H", self.port))
        return b

    def __str__(self):
        if self.type == CMD_CONNECT:
            return f"{self.host.hostname}:{self.port} TCP"
        else:
            return f"{self.host.hostname}:{self.port} UDP"


class ConnectionSpeeds:  # downspeed followed by upspeed always
    def __init__(self, upspeed, downspeed):
        self.upspeed = upspeed
        self.downspeed = downspeed

    def write(self):
        b = bytearray([])
        b.extend(struct.pack("!LL", self.downspeed, self.upspeed))
        return b

    def __str__(self):
        return f"{self.downspeed}B/s down, {self.upspeed}B/s up"

    @classmethod
    def read(cls, byte_wrapper: DataWrapper):
        downspeed, upspeed = struct.unpack("!LL", byte_wrapper.read_exact(8))
        return cls(upspeed, downspeed)


class BufferTcpExchange:
    def read_from_reticulum_side(self):
        while True:
            try:
                data = self.wrapped_buffer.read(DEFAULT_PACKET_SIZE)
                if data != None:
                    self.filter_choke.read_pause(len(data))
                    # print(f"read {len(data)}")
                else:
                    break
                self.socket.sendall(data)
            except (
                OSError,
                EndException,
            ):  # if we can't send to socket, it's cooked then return.
                break
        self.teardown_remote()

    def write_to_reticulum_side(self):
        while True:
            try:
                data = self.socket.read(DEFAULT_PACKET_SIZE)
                if data != None:
                    if len(data) != 0:
                        # print("before pause")
                        self.filter_choke.write_pause(len(data))
                        # print("after pause")
                        self.wrapped_buffer.sendall(data)
                    else:
                        break
                else:
                    print("none write")
            except EndException as exception:
                break

        self.teardown_remote()

    # if the other side told us to close or something happened locally
    def teardown(self):
        print(f"Ending socket {self.wrapped_buffer.id}")
        self.wrapped_buffer.cancel()
        self.socket.cancel()
        ## generally the threads will teardown themselves at this piont.

    # if our local side's socket disconnects we should notify the other side
    def teardown_remote(self):
        if not self.torn_down_by_remote:
            print(f"Ending socket through remote {self.wrapped_buffer.id}")
            self.torn_down_by_remote = True
            self.destroy_buffer_func()
            self.teardown()

    def __init__(
        self,
        wrapped_buffer: BufferWrapper,
        wrapped_socket: SocketWrapper,
        filter_choke,
        destroy_buffer_func,
    ):
        self.socket = wrapped_socket
        self.filter_choke = filter_choke
        self.wrapped_buffer = wrapped_buffer
        self.torn_down_by_remote = False
        self.destroy_buffer_func = destroy_buffer_func

        self.read_thread = threading.Thread(
            target=self.read_from_reticulum_side, args=(), daemon=True
        )
        self.write_thread = threading.Thread(
            target=self.write_to_reticulum_side, args=(), daemon=True
        )
        self.read_thread.start()
        self.write_thread.start()
