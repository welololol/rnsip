from server_settings import ServerSettings
import RNS
import time
import threading
import struct
import socket
from server_settings import Filter
import chokes
from utility import *
from const import *


class Client:
    def __init__(self, settings):
        self.settings = settings
        self.client_link = None
        self.destination_bytes = convert_str_to_destination(settings.destination)
        self.attempt_connection()

    def attempt_connection(self):
        RNS.Link(
            self.destination_bytes,
            established_callback=self.new_link,
            closed_callback=self.closed_link,
        )

    def new_link(self, link):
        print(f"sucessfully connected to <{self.settings.destination}>")
        self.client_link = ClientLink(link, self)

    def closed_link(self, link):
        current_link = self.client_link  # 90% sure it'll be the same ones as we close unless the code has really fucked up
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
        self.channel = link.get_channel()
        self.master_buffer = MasterBufferClient(self, self.channel)

    def new_connection(self, tcp_socket_connection, connection_type=None):
        # techincally two connections could happen at once and overwrite the id but I'm not worried bout that rn
        self.connection_lock.acquire()
        id = self.id_rolling + 1
        self.id_rolling = id
        self.connection_lock.release()

        self.connections[id] = SocksClientConnection(
            tcp_socket_connection, self, id, connection_type=connection_type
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


class MasterBufferClient:
    def master_interaction_thread(self):
        password = self.client_link.client.settings.password
        self.wrapper_buffer.write(struct.pack("!BH", AUTH_PASS, len(password)))
        self.wrapper_buffer.write(password.encode("utf-8")[:65536])

        cmd = struct.unpack("!B", self.wrapper_buffer.read_exact(1))[0]
        if cmd != ACCEPT_AND_ANNC:
            print("Server has rejected the client.")
            pass

        self.client_link.server_settings = ServerSettings.from_bytes(
            self.wrapper_buffer.read_exact
        )
        self.client_link.server_settings.print("Server")

        # by this point, the connection has be initialised.
        # the only thing the client needs to listen for is the server tearing down a connection
        # the only thing the server is listening for, is the client creating connections and also tearing them down
        # these are independant in the sense that we aren't looking for a reply, because the reply is sent in a different
        # buffer than the master one. So while possibly confusing, we don't have any syncing queue here, we just send
        # requests directly and assume that it'll be fine.

        # BUT, we need a loop to receive server data (for the tearing down of connections if the server does that)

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
        self.wrapper_buffer = ReticulumBufferWrapper(channel, 0)
        self.client_link = client_link

        threading.Thread(
            target=self.master_interaction_thread, args=(), daemon=True
        ).start()

    def close_connection(self, id):
        new_connection = struct.pack("!BI", END_CONNECTION, id)
        self.wrapper_buffer.write(new_connection)


class SocksClientConnection:
    def handshake(self, connection_type=None):
        if connection_type == None:

            def recv_wrapped(len_data):
                return read_exact_from_socket(self.tcp_socket, len_data)

            connection_type = ConnectionType.read_buf(recv_wrapped)
            generated_connection = None
        else:
            generated_connection = True

        b = connection_type.write()
        self.buffer_wrapper.write(b)

        # the server then only replies with if the command is succesful given by the standard
        # however it doesn't reply with the destination port or whatever cause it's irrevalant for the most part
        # so we instead just fake it back to the client

        server_response = struct.unpack("!B", self.buffer_wrapper.read_exact(1))[0]
        if server_response != REP_SUCCEEDED:
            print(f"Connection failed {server_response}")
            self.tcp_socket.shutdown(socket.SHUT_RDWR)
            self.tcp_socket.close()
        else:
            filter_id = struct.unpack("!B", self.buffer_wrapper.read_exact(1))[0]
            if generated_connection == None:
                self.tcp_socket.sendall(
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

            self.finished_handshake = True

            def destroy_buffer():
                self.client_link.close_connection_remote(self.buffer_wrapper.id)

            choke = chokes.FilterChoke(
                Filter(
                    None,
                    ConnectionSpeeds(100000000, 100000000),
                    None,
                    None,
                    None,
                    None,
                    None,
                )
            )

            self.exchange_buffer = BufferTcpExchange(
                self.buffer_wrapper, choke, self.tcp_socket, destroy_buffer
            )

    def teardown(self, internal=True):
        # if internal then propagate upwards to clientlink so that the other side knows, if not just delete
        print(f"[{self.buffer_wrapper.id}] is being torn-down")
        self.buffer_wrapper.clear_all_blocking()
        if self.finished_handshake:
            self.exchange_buffer.teardown_socket()
        else:
            ## must be paused on handshake
            self.tcp_socket.close()
        if internal == True:
            self.client_link.close_connection_remote(self.buffer_wrapper.id)

    def __init__(self, tcp_socket, client_link, buffer_id, connection_type=None):
        self.buffer_wrapper = ReticulumBufferWrapper(client_link.channel, buffer_id)
        self.tcp_socket = tcp_socket
        self.client_link = client_link
        self.finished_handshake = False

        self.tcp_socket.setsockopt(socket.SOL_SOCKET, socket.SO_KEEPALIVE, 1)
        threading.Thread(
            target=self.handshake,
            args=(),
            kwargs={"connection_type": connection_type},
            daemon=True,
        ).start()
