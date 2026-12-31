import socket
import threading
import RNS
from .read_parser import SocketWrapper
from .const import *
from .utility import *


class PortForward:
    def __init__(
        self,
        settings,
        client_link,
    ):
        self.client = client_link
        self.local_connection = settings.local_connection
        self.remote_connection = settings.remote_connection
        udp = self.local_connection == CMD_UDP_ASSOCIATE
        print(udp)
        if udp:
            threading.Thread(target=self.udp_listener, args=(), daemon=False).start()
        else:
            threading.Thread(target=self.tcp_listener, args=(), daemon=False).start()

    def udp_listener(self):
        socket_wrapper = SocketWrapper(tcp_connection)
        print(
            f"attempting to make connection to {self.remote_connection} from {self.local_connection}"
        )
        self.client.new_connection(
            socket_wrapper, connection_type=self.remote_connection
        )

    def tcp_listener(self):
        with socket.socket() as self.listening_sock:
            ## allows for quick rebinding
            self.listening_sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            self.listening_sock.bind(
                (self.local_connection.host.hostname, self.local_connection.port)
            )
            self.listening_sock.listen()
            print(
                f"listening on {self.local_connection.host.hostname}:{self.local_connection.port}"
            )
            while True:
                client_soc, client_address = self.listening_sock.accept()
                # Send each "client_soc" connection as a parameter to a thread.
                threading.Thread(
                    target=self.connection, args=(client_soc,), daemon=True
                ).start()

    def teardown(self):
        self.listening_sock.shutdown(socket.SHUT_RDWR)
        self.listening_sock.close()

    def connection(self, tcp_connection):
        socket_wrapper = SocketWrapper(tcp_connection)
        print(
            f"attempting to make connection to {self.remote_connection} from {self.local_connection}"
        )
        self.client.new_connection(
            socket_wrapper, connection_type=self.remote_connection
        )
