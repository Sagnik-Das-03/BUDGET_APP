"""Transactions queued on the phone, handed to the desktop over the Wi-Fi.

    wire.py      what both sides share: keys, sealing, discovery packets
    queue.py     phone: the queue itself
    entry.py     phone: what may be queued, for the Queue page and quick add
    host.py      phone: answers a desktop that is linked, or being linked
    desktop.py   desktop: finds the phone, collects, asks, adds

The desktop always makes the contact, so it never has to be open to the
network, and only while someone has switched it on at both ends. Linking is like Bluetooth's: the two agree on a key, and both show a
number made from it. Someone in between would cause two different numbers, and
the first message is a commitment so they can't search for a matching one.
Everything after that is sealed with keys made from it."""
