import RNS
import socket
import threading
from asyncio import Timeout


class EndException(Exception):
    """
    to be called when the stream is ended, either the buffer or socket is torn down
    or in the case of a byte stream, if it's out of data.
    """


class DataWrapper:
    """
    May block depending on how the parent
    """

    def __init__(self):
        self.is_cancel = False

    def read(self, bytes_to_read: int):
        raise EndException()

    def read_exact(self, bytes_to_read: int):
        read = bytearray([])
        while bytes_to_read != 0:
            data = self.read(bytes_to_read)
            bytes_to_read -= len(data)
            read.extend(data)
        return read

    def sendall(self, data: bytes | bytearray):
        raise EndException()

    def bytes_left(self):
        return None

    """
    If you need to cancel the parser to stop it from blocking forever.
    """

    def cancel(self):
        self.is_cancel = True

class ByteWrapper(DataWrapper):
    def __init__(self, data: bytes | bytearray):
        super().__init__()
        if isinstance(data, bytes):
            data = bytearray(data)
        self.data = data

    def read(self, bytes_to_read):
        return self.read_exact(min(bytes_to_read, len(self.data)))

    def read_exact(self, bytes_to_read):
        if bytes_to_read > len(self.data):
            raise EndException
        cut = bytes(self.data[:bytes_to_read])
        del self.data[:bytes_to_read]
        return cut

    def bytes_left(self):
        return len(self.data)


class SocketWrapper(DataWrapper):
    def __init__(self, socket):
        super().__init__()
        socket.settimeout(1)
        self.socket = socket

    def read(self, bytes_to_read):
        data = None
        while data == None:
            try:
                data = self.socket.recv(bytes_to_read)
                if len(data) == 0:
                    raise EndException
            except TimeoutError:
                pass
            except ConnectionError:
                pass
            finally:
                if self.is_cancel:
                    raise EndException
        return data

    def sendall(self, data):
        self.socket.sendall(data)

    def cancel(self):
        super().cancel()
        try:
            self.socket.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
        try:
            self.socket.close()
        except OSError:
            pass


class BufferWrapper(
    DataWrapper
):  # Utility class because the reticulum callback thing is kinda ass to use otherwise and likes to break
    def __init__(self, channel, id):
        super().__init__()
        self.buffer = RNS.Buffer.create_bidirectional_buffer(
            id, id, channel, self.data_in
        )
        self.new_data = threading.Event()
        self.broken = False
        self.id = id
        self.held = 0

    def data_in(
        self, len
    ):  # we don't honestly care about the len value too much. we just need the callback so everything doesn't stall forever
        self.new_data.set()

    def wait_for_data(self):
        cleared = self.new_data.wait(timeout=10)
        if cleared:
            self.new_data.clear()

    def check_if_cancel(self):
        if self.is_cancel:
            raise EndException

    def read(self, bytes_to_read):
        while True:
            self.check_if_cancel()
            data = self.buffer.read(bytes_to_read)
            # print(f"buffer: {data}")
            if data == None:
                self.new_data.clear()
                self.new_data.wait(timeout=10)
            elif len(data) == 0:
                raise EndException
            else:
                return data

    def sendall(self, data):
        self.check_if_cancel()
        a = self.buffer.write(data)
        if a != len(data):
            print("didn't write everything")
            raise Exception  # not sure what exception to even raise here, because I don't think this can even happen looking into rns's codebase
        self.check_if_cancel()
        self.buffer.flush()  # flush seems to be requried or everything breaks
        self.check_if_cancel()

    def cancel(self):
        super().cancel()
