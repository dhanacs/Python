import uuid
import time
import threading

from collections import deque

class Message:
    id:str
    payload:str
    enqueued_at:float
    expires_at:float

    def __init__(self, payload):
        self.id = uuid.uuid4().hex
        self.payload = payload
        self.enqueued_at = time.monotonic()
        self.expires_at = 0

class Queue:
    locks:dict
    lock:threading.Lock
    queues:dict
    reaper:threading.Thread
    stop:threading.Event

    def __init__(self):
        self.queues = {}
        self.locks = {}
        self.lock = threading.Lock()
        self.stop = threading.Event()

        # setup the reaper thread
        self.reaper = threading.Thread(target=self.reapMessages, daemon=True)
        self.reaper.start()

    def reapQueueMessages(self, topic):
        now = time.monotonic()
        for i in range(len(self.queues[topic])):
            message = self.queues[topic].popleft()
            if message.expires_at <= now:
                # discard this expired message
                continue
            else:
                self.queues[topic].append(message)

    def reapMessages(self):
        while not self.stop.is_set():
            for topic in self.queues:
                with self.locks[topic]:
                    self.reapQueueMessages(topic)
            self.stop.wait(0.1)

    def publish(self, topic, payload, ttl) -> None:
        with self.lock:
            if topic not in self.queues:
                self.queues[topic] = deque()
                self.locks[topic] = threading.Lock()

        with self.locks[topic]:
            message = Message(payload)
            message.expires_at = message.enqueued_at + ttl
            self.queues[topic].append(message)
            return message.id

    def consume(self, topic) -> Message | None:
        if topic not in self.queues:
            return None

        with self.locks[topic]:
            now = time.monotonic()
            while len(self.queues[topic]) > 0:
                message = self.queues[topic].popleft()
                if message.expires_at > now:
                    return message
            return None

    def close(self):
        self.stop.set()
        self.reaper.join()

if __name__ == "__main__":
    # 1. FIFO order within a topic
    q = Queue()
    q.publish("t", "a", ttl=30); q.publish("t", "b", ttl=30); q.publish("t", "c", ttl=30)
    assert q.consume("t").payload == "a"
    assert q.consume("t").payload == "b"
    assert q.consume("t").payload == "c"
    assert q.consume("t") is None
    q.close()

    # 2. Unknown topic and drained topic both return None (never raise)
    q = Queue()
    assert q.consume("missing") is None
    q.publish("t", "x", ttl=30)
    assert q.consume("t").payload == "x"
    assert q.consume("t") is None
    q.close()

    # 3. Topics are independent FIFOs
    q = Queue()
    q.publish("a", "1", ttl=30); q.publish("b", "2", ttl=30)
    assert q.consume("b").payload == "2"
    assert q.consume("a").payload == "1"
    q.close()

    # 4. Lazy TTL: an expired head is skipped on consume
    q = Queue()
    q.publish("t", "old", ttl=0.1); q.publish("t", "new", ttl=30)
    time.sleep(0.2)
    assert q.consume("t").payload == "new"
    assert q.consume("t") is None
    q.close()

    # 5. Eager reaper clears expired messages with NO consume call
    q = Queue()
    for i in range(100):
        q.publish("x", f"m{i}", ttl=0.1)
    time.sleep(0.5)                       # reaper wakes ~5 times
    assert len(q.queues["x"]) == 0
    q.close()
    assert not q.reaper.is_alive()

    # 6. Reaper removes from the MIDDLE, preserving FIFO order of survivors
    q = Queue()
    q.publish("y", "A", ttl=30); q.publish("y", "B", ttl=0.1)
    q.publish("y", "C", ttl=30); q.publish("y", "D", ttl=0.1); q.publish("y", "E", ttl=30)
    time.sleep(0.5)
    assert [m.payload for m in q.queues["y"]] == ["A", "C", "E"]
    q.close()

    # 7. publish returns a unique id string
    q = Queue()
    ids = {q.publish("t", str(i), ttl=30) for i in range(1000)}
    assert len(ids) == 1000
    assert all(isinstance(i, str) for i in ids)
    q.close()

    # 8. close() returns promptly and stops the reaper
    q = Queue()
    t0 = time.monotonic(); q.close(); dt = time.monotonic() - t0
    assert dt < 0.15, dt
    assert not q.reaper.is_alive()

    print("all Problem 7 tests passed")
