import RNS
import time
import threading
import struct
import socket

from .client_settings import ForwardOptionClient, SocksOptionClient
from .connection import ConnectionSpeeds
from .read_parser import ByteWrapper
from .connection import BufferTcpExchange
from .server import Connection
from .connection import ConnectionType
from .read_parser import SocketWrapper, BufferWrapper
from .server_settings import ServerSettings
from .forward import PortForward
from .socks import SocksProxyLocal
from .server_settings import Filter
from .utility import *
from .const import *


class Client:
    def __init__(self, settings):
        self.settings = settings
        self.client_link = None
        self.rejected_by_server = False
        self.destination_bytes = convert_str_to_destination(settings.destination)
        self.attempt_connection()

    def attempt_connection(self):
        if self.rejected_by_server:
            print("Rejected by server, quitting")
            return

        RNS.Link(
            self.destination_bytes,
            established_callback=self.new_link,
            closed_callback=self.closed_link,
        )

    def new_link(self, link):
        print(f"sucessfully connected to <{self.settings.destination}>")
        link.identify(self.settings.identity)
        self.client_link = ClientLink(link, self)

    def closed_link(self, link):
        current_link = self.client_link  # 90% sure it'll be the same ones as we close unless the code has really fucked up
        print("link has been torn down")
        if current_link:
            current_link.teardown()

        self.attempt_connection()


class ClientLink:
    def __init__(self, link, client):
        self.id_rolling = 0
        self.connection_lock = threading.Lock()
        self.link = link
        self.client = client
        self.connections = {}
        self.client_options = []
        self.channel = link.get_channel()
        self.server_settings = None  # get initialised after you properly connect
        self.master_buffer = MasterBufferClient(self, self.channel)

        for option in client.settings.options:
            if isinstance(option, ForwardOptionClient):
                self.client_options.append(PortForward(option, self))
            elif isinstance(option, SocksOptionClient):
                self.client_options.append(SocksProxyLocal(option, self))
            else:
                print("properly implement errors later")
                raise Exception

    def new_connection(self, socket_wrapper: SocketWrapper, connection_type=None):
        self.connection_lock.acquire()
        id = self.id_rolling + 1
        self.id_rolling = id
        self.connection_lock.release()

        self.connections[id] = SocksClientConnection(
            socket_wrapper, self, id, connection_type=connection_type
        )

    def close_connection_remote(self, id):
        self.master_buffer.close_connection(id)
        self.close_connection_local(id)

    def close_connection_local(self, id):
        self.connection_lock.acquire()
        connection = self.connections.get(id)
        if connection != None:
            connection.teardown(internal=False)
            del self.connections[id]
        else:
            print(f"trying to close a connection that does not exist [{id}]")
        self.connection_lock.release()

    def teardown(self):
        RNS.log("TEARING DOWN LINK (kill all connections?)")
        for connection in self.connections.values():
            connection.teardown(
                internal=False
            )  # we don't have to send stuff to the server to kill the connections
            # because we are breaking the link anyways
        self.link.teardown()

        for client_option in self.client_options:
            client_option.teardown()

    def server_rejected(self):
        self.client.rejected_by_server = True
        self.teardown()


class MasterBufferClient:
    def initialisation(self):
        password = self.client_link.client.settings.password
        self.wrapper_buffer.sendall(struct.pack("!BH", AUTH_PASS, len(password)))
        self.wrapper_buffer.sendall(password.encode("utf-8")[:65536])

        cmd = struct.unpack("!B", self.wrapper_buffer.read_exact(1))[0]
        if cmd != ACCEPT_AND_ANNC:
            self.client_link.server_rejected()
            print("Server has rejected the client.")
            print("idk how to signal this upwards")

        announce_length = struct.unpack("!H", self.wrapper_buffer.read_exact(2))[0]
        data = self.wrapper_buffer.read_exact(announce_length)
        self.client_link.server_settings = ServerSettings.read(ByteWrapper(data))
        self.client_link.server_settings.print("Server")

        # by this point, the connection has be initialised.
        # the only thing the client needs to listen for is the server tearing down a connection
        # the only thing the server is listening for, is the client creating connections and also tearing them down
        # these are independant in the sense that we aren't looking for a reply, because the reply is sent in a different
        # buffer than the master one. So while possibly confusing, we don't have any syncing queue here, we just send
        # requests directly and assume that it'll be fine.

        # BUT, we need a loop to receive server data (for the tearing down of connections if the server does that)
        threading.Thread(target=self.forever_loop, args=(), daemon=True).start()
        return True

    def forever_loop(self):
        while True:
            cmd_return = struct.unpack("!B", self.wrapper_buffer.read_exact(1))
            cmd = cmd_return[0]
            if cmd == END_CONNECTION:
                connection_id = struct.unpack("!I", self.wrapper_buffer.read_exact(4))[
                    0
                ]
                threading.Thread(
                    target=self.client_link.close_connection_local,
                    args=(connection_id,),
                    daemon=True,
                ).start()
            else:
                pass

    def __init__(self, client_link, channel):
        self.wrapper_buffer = BufferWrapper(channel, 0)
        self.client_link = client_link
        self.initialisation()

    def close_connection(self, id):
        new_connection = struct.pack("!BI", END_CONNECTION, id)
        self.wrapper_buffer.sendall(new_connection)


class SocksClientConnection:
    def __init__(
        self,
        tcp: SocketWrapper|None,
        client_link: ClientLink,
        buffer_id: int,
        connection_type=None,
    ):
        self.buffer_id = buffer_id
        self.buffer_wrapper = BufferWrapper(client_link.channel, buffer_id)
        self.tcp = tcp
        self.client_link = client_link
        self.finished_handshake = False

        # self.tcp.setsockopt(socket.SOL_SOCKET, socket.SO_KEEPALIVE, 1)
        threading.Thread(
            target=self.handshake,
            args=(),
            kwargs={"connection_type": connection_type},
            daemon=True,
        ).start()

    def handshake(self, connection_type=None):
        if connection_type == None:
            assert self.tcp
            connection_type = ConnectionType.read(self.tcp)
            generated_connection = None
        else:
            generated_connection = True

        print(f"[{self.buffer_id}] -> {connection_type}")
        print(0)
        b = connection_type.write()
        print(1)
        self.connection_type = connection_type
        print(connection_type, connection_type.type, CMD_CONNECT)
        print(2)

        if connection_type.type == CMD_CONNECT:
            self.tcp_exchange(b,connection_type, generated_connection)


    def tcp_exchange(self,b, connection_type, generated_connection):
        self.buffer_wrapper.sendall(b)

        print("HI")
        # the server then only replies with if the command is succesful given by the standard
        # however it doesn't reply with the destination port or whatever cause it's irrevalant for the most part
        # so we instead just fake it back to the client

        server_response = struct.unpack("!B", self.buffer_wrapper.read_exact(1))[0]
        print("response")
        if server_response != REP_SUCCEEDED:
            self.tcp.cancel()
            print(f"[{self.buffer_id}]:{connection_type} failed")
        else:
            filter_id = struct.unpack("!B", self.buffer_wrapper.read_exact(1))[0]
            print("success")
            if generated_connection == None:
                self.tcp.sendall(
                    bytes(
                        [
                            SOCKS_VERSION,
                            REP_SUCCEEDED,
                            0x00,
                            ATYP_IPV4,
                            0,
                            0,
                            0,
                            0,
                            0,
                            0,
                        ]
                    )
                )
            # gives some bogus response equivalent to "yea we gonna sent all your traffic to 0.0.0.0:0,
            # don't worry about it the operation was successful. trust me bro.

            def destroy_buffer():
                self.client_link.close_connection_remote(self.buffer_wrapper.id)

            print(
                f"[{self.buffer_id}]:{connection_type} connected on with filter:{filter_id}"
            )

            # print(self.client_link.server_settings)
            # print(self.client_link.server_settings._filter_chokes)
            local_filter_choke = self.client_link.server_settings._filter_chokes[
                filter_id
            ]
            self.finished_handshake = True
            print("change")
            self.exchange_buffer = BufferTcpExchange(
                self.buffer_wrapper, self.tcp, local_filter_choke, destroy_buffer
            )

    def udp_exchange():
        pass

    def teardown(self, internal=True):
        # if internal then propagate upwards to clientlink so that the other side knows, if not just delete
        print(
            f"[{self.buffer_id}]:{self.connection_type} is being torndown internal:{internal}"
        )
        self.buffer_wrapper.cancel()
        if self.finished_handshake:
            self.exchange_buffer.teardown()
        else:
            self.tcp.cancel()
        if internal == True:
            self.client_link.close_connection_remote(self.buffer_wrapper.id)
