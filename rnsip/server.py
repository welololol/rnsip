import vendor.sockslib as sockslib
from read_parser import EndException
from read_parser import SocketWrapper
from connection import ConnectionType, BufferTcpExchange
from read_parser import BufferWrapper
from tracemalloc import DomainFilter
from asyncio.constants import ACCEPT_RETRY_DELAY
import threading
import RNS
import struct
import socket
import time
import filtering
import chokes
from utility import *
from const import *


class Server:  # only one instance of this exists
    def __init__(self, settings):
        self.settings = settings
        self.latest_link_id = 100000  # we start at a higher id just so that links look different than other ids, doesn't cost anything really
        # as we already putting everything in a dict anyways, so this is just arbitary.
        self.links = {}
        destination = RNS.Destination(
            settings._identity,
            RNS.Destination.IN,
            RNS.Destination.SINGLE,
            APP_NAME,
            SOCKS_ASPECT,
        )
        destination.accepts_links(accepts=True)
        self.destination = destination

        threading.Thread(target=self.announcement_loop, args=(), daemon=False).start()
        destination.set_link_established_callback(self.link_connection)

    def announcement_loop(self):
        settings_bytes = self.settings.to_bytes()
        while True:
            print(f"Announced Destination: {RNS.prettyhexrep(self.destination.hash)}")
            if self.settings._hidden:
                self.destination.announce()
            else:
                self.destination.announce(app_data=settings_bytes)
            time.sleep(self.settings._announcement_rate * 60)

    def link_connection(self, link):
        # shouldn't link have their own id, can't find api for it?
        # not sure if we need a lock cause I don't think the callback makes a new thread, check later.
        id = self.latest_link_id + 1
        self.latest_link_id = id
        server_link = ServerLink(self, link, id)
        self.links[id] = server_link

        def on_close(link):
            print(server_link)
            server_link.teardown()

        link.set_link_closed_callback(on_close)


class ServerLink:  # This is the per client/link connection
    def __init__(self, server, link, link_id):
        self.server = server
        self.link = link
        self.link_id = link_id
        self.connections = {}  ## int to connections but we actually use a directory
        self.channel = link.get_channel()
        self.adding_connections_lock = threading.Lock()
        self.master_buffer = MasterBufferServer(self, self.channel)
        self.accepting = False
        print(f"creation of link: {link_id}")
        self.buffer_of_connections(1)

    def teardown(self):
        RNS.log("TEARING DOWN LINK (kill all connections?)")

        self.link.teardown()
        print(self.connections)
        for connection in self.connections.values():
            connection.teardown(internal=False)
        self.master_buffer.teardown()
        self.link = None

    def buffer_of_connections(self, latest_buffer_id):
        self.adding_connections_lock.acquire()
        for id in range(latest_buffer_id, latest_buffer_id + DEFAULT_CONNECTION_BUFFER):
            if self.connections.get(id) == None:
                self.connections[id] = Connection(self, id)
        self.adding_connections_lock.release()

    def close_connection_remote(self, id):
        self.master_buffer.close_connection_signal(id)

    def close_connection_local(self, id):
        connection = self.connections.get(id)
        if connection != None:
            self.connections[id].teardown(internal=False)
            del self.connections[
                id
            ]  # allows the underlying connection to be garbage collected


class MasterBufferServer:
    def master_interaction_thread(self):
        try:
            settings = self.server_link.server.settings
            buffer = self.buffer

            initial_request = struct.unpack(
                "!BH", buffer.read_exact(3)
            )  ## change later
            cmd = initial_request[0]
            if cmd != 0x01:
                print(f" client send invalid command {cmd}")
                self.server_link.teardown_link()

            password_len = initial_request[1]
            password = buffer.read_exact(password_len).decode("utf-8", errors="replace")
            if password != settings._password and settings._password != "":
                buffer.sendall(struct.pack("!B", INVALID))
                self.server_link.teardown()
                return

            identity = (
                self.server_link.link.get_remote_identity()
            )  ## identity check at some point TODO

            print(settings._allowed_identities)
            print(identity,identity.get_public_key())
            if not identity.hash in settings._allowed_identities and len(
                settings._allowed_identities
            ):
                print(f"{identity} not allowed in")
                buffer.sendall(struct.pack("!B", INVALID))
                self.server_link.teardown()

            announce_data = settings.to_bytes()
            buffer.sendall(struct.pack("!BH", ACCEPT_AND_ANNC, len(announce_data)))
            buffer.sendall(announce_data)
            self.server_link.accepting = True
            while self.server_link.link != None:
                cmd = struct.unpack("!B", buffer.read_exact(1))[0]
                if cmd == END_CONNECTION:
                    connection_id = struct.unpack("!I", buffer.read_exact(4))[0]
                    threading.Thread(
                        target=self.server_link.close_connection_local,
                        args=(connection_id,),
                        daemon=True,
                    ).start()
                else:
                    pass
        except EndException:
            pass

    def teardown(self):
        self.buffer.cancel()

    def __init__(self, server_link, channel):
        self.server_link = server_link
        self.buffer = BufferWrapper(channel, 0)
        threading.Thread(
            target=self.master_interaction_thread, args=(), daemon=True
        ).start()

    def close_connection_signal(self, id):
        new_connection = struct.pack("!BI", END_CONNECTION, id)
        self.buffer.sendall(new_connection)


class Connection:  ## an individual tcp or udp connection (not really udp but that'll be insideo f this)
    def __init__(self, server_link, buffer_id):
        self.buffer_id = buffer_id
        self.buffer = BufferWrapper(server_link.channel, buffer_id)
        self.server_link = server_link
        self.finished_handshake = False
        self.torndown = False
        self.remote_socket = None
        self.buffer_exchange = None
        self.handshake_thread = threading.Thread(
            target=self.handshake, args=(), daemon=True
        ).start()

    def teardown(self, internal=True):
        # if internal then propagate upwards to clientlink so that the other side knows, if not just delete
        print(
            f"[{self.server_link.link_id}] [{self.buffer.id}] is being torn-down {internal}"
        )
        self.torndown = True
        self.buffer.cancel()
        if self.buffer_exchange:
            self.buffer_exchange.teardown()
        if self.remote_socket:
            self.remote_socket.close()
        if internal == True:
            self.server_link.close_connection_remote(self.buffer_id)

    def handshake(self):
        try:
            connection_type = ConnectionType.read(self.buffer)
            if not self.server_link.accepting:
                self.buffer.sendall(bytes([REP_FAILURE]))
                return

            self.server_link.buffer_of_connections(self.buffer.id)
            print(
                f"[{self.server_link.link_id}] [{self.buffer.id}] from request connection has been formed to {connection_type}"
            )
            new_address, choke, choke_id = filtering.filter_ip_based_on_settings(
                connection_type, self.server_link.server.settings
            )
            if new_address != None:
                self.buffer.sendall(struct.pack("!BB", REP_SUCCEEDED, choke_id))
                connection_type.host.hostname = new_address
                if connection_type.type == CMD_CONNECT:
                    self.run_connect(connection_type, choke)
                else:
                    print(f"invalid cmd for handshake {connection_type.type}")
            else:
                self.buffer.sendall(bytes([REP_FAILURE]))
        except EndException:
            print("ended early")

    def get_connection_type():
        pass

    def run_connect(self, connection_type: ConnectionType, choke):

        proxy = choke.filter._socks_proxy
        if proxy == None:
            if connection_type.type == ATYP_IPV6:
                self.remote_socket = socket.socket(socket.AF_INET6, socket.SOCK_STREAM)
            else:
                self.remote_socket = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            self.remote_socket.setsockopt(socket.SOL_SOCKET, socket.SO_KEEPALIVE, 1)
            self.remote_socket.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        else:
            if connection_type.type == ATYP_IPV6:
                sock = sockslib.SocksSocket(ip_protocol=socket.AF_INET6)
            else:
                sock = sockslib.SocksSocket()
            address, port = proxy.split(":")
            sock.set_proxy((address, int(port)))

            self.remote_socket = sock

        print(f"has proxy: {proxy}")

        if connection_type.type == ATYP_IPV6:
            self.remote_socket.connect(
                (connection_type.host.hostname, connection_type.port, 0, 0)
            )
        else:
            self.remote_socket.connect(
                (connection_type.host.hostname, connection_type.port)
            )

        if self.torndown:
            return

        socket_wrapper = SocketWrapper(self.remote_socket)
        self.buffer_exchange = BufferTcpExchange(
            self.buffer, socket_wrapper, choke, self.teardown
        )

    def run_udp_associate():
        pass

    def run_bind():
        pass
