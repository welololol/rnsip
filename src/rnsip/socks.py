# from read_parser import SocketWrapper
import RNS
import socket
import struct
import threading

from .read_parser import SocketWrapper
from .utility import *


class SocksProxyLocal:
    def __init__(self, option_settings, client_link):
        self.client_link = client_link
        self.option_settings = option_settings
        self.socks_host = option_settings.socks_host
        self.torndown = False
        threading.Thread(target=self.listener, args=(), daemon=False).start()

    def listener(self):
        with socket.socket() as self.listening_sock:
            ## allows for quick rebinding
            self.listening_sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            print(f"listening on {str(self.socks_host.host)}:{self.socks_host.port}")
            self.listening_sock.bind((str(self.socks_host.host), self.socks_host.port))
            self.listening_sock.listen()
            while not self.torndown:
                client_soc, _client_address = self.listening_sock.accept()
                # Send each "client_soc" connection as a parameter to a thread.
                threading.Thread(
                    target=self.connection, args=(client_soc,), daemon=True
                ).start()

    def teardown(self):
        self.torndown = True
        self.listening_sock.shutdown(socket.SHUT_RDWR)
        self.listening_sock.close()

    def connection(
        self,
        con,
    ):
        # print(con, client)
        socket_parser = SocketWrapper(con)
        initial_request = struct.unpack("!BB", socket_parser.read_exact(2))
        version = initial_request[0]
        hdr = initial_request[1]
        # we ignore all methods for initiation cause we just accept it caues it's localhost
        methods = socket_parser.read_exact(hdr)
        con.sendall(
            bytes([0x05, 0x00])
        )  ## version number + we don't auth you don't have to send anything you good

        # after faking the auth process, we just start making a connection

        self.client_link.new_connection(socket_parser)
