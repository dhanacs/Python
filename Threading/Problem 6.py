import uuid
import time
import threading

from collections import deque
from dataclasses import dataclass, field

# dataclass reduces code
@dataclass
class Message:
    payload:str
    id:str = field(default_factory=lambda: uuid.uuid4().hex)
    enqueued_at:float = field(default_factory=time.monotonic)
    expires_at:float = field(init=False)

class Queue6:
    locks:dict
    lock:threading.Lock
    queues:dict

    def __init__(self):
        self.queues = {}
        self.locks = {}
        self.lock = threading.Lock()

    def publish(self, topic, payload, ttl) -> None:
        with self.lock:
            if topic not in self.queues:
                self.queues[topic] = deque()
                self.locks[topic] = threading.Lock()

        # set the expiry time on the message using ttl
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

if __name__ == "__main__":
    q = Queue6()
    q.publish("t", "a", ttl=0.1)
    q.publish("t", "b", ttl=10)
    time.sleep(0.2)
    print(q.consume("t").payload)   # → "b"   ("a" dropped as expired)
    print(q.consume("t"))           # → None