## limits the max throughspeed
import time
import threading
 
BUFFER_TIME = 0.05

class FilterChoke():
    def __init__(self, filter):
        self.filter = filter
        self.send_time = time.perf_counter()
        self.recv_time = time.perf_counter()
        self.recv_lock = threading.Lock()
        self.send_lock = threading.Lock()

    def write_pause(self, bytes_written):
        self.send_lock.acquire()
        send_time = self.send_time
        send_time += bytes_written / self.filter.connection_speed.downspeed

        current_time = time.perf_counter()
        if current_time < send_time:
            self.send_time = send_time
            self.send_lock.release()
            time.sleep(send_time - current_time)
        else:
            self.send_time = max(current_time - BUFFER_TIME, send_time)
            self.send_lock.release()

    def read_pause(self, bytes_read):
        self.recv_lock.acquire()
        recv_time = self.recv_time
        recv_time += bytes_read / self.filter.connection_speed.upspeed

        current_time = time.perf_counter()
        if current_time < recv_time:
            self.recv_time = recv_time
            self.recv_lock.release()
            time.sleep(recv_time - current_time)
        else:
            self.recv_time = max(current_time - BUFFER_TIME, recv_time)
            self.recv_lock.release()
