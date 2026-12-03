from read_parser import SocketWrapper
import socket
import threading
import RNS
from const import *
from utility import *


class TCPPortForward:
    def __init__(
        self,
        settings,
        client_link,
    ):
        self.client = client_link
        self.remote_connection = settings.remote_connection
        self.local_connection = settings.local_connection
        threading.Thread(target=self.listener, args=(), daemon=False).start()

    def listener(self):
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
        if hasattr(self.client, "client_link"):
            print(
                f"attempting to make connection to {self.remote_connection} from {self.local_connection}"
            )
            self.client.client_link.new_connection(
                socket_wrapper, connection_type=self.remote_connection
            )
        else:
            print(
                f"attempted to make connection to {self.remote_connection} from {self.local_connection} but link has not been formed"
            )
