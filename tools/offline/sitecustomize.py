"""Reject Python socket operations in the local verification subprocesses."""

import sys

NETWORK_EVENTS = {
    "socket.bind",
    "socket.connect",
    "socket.getaddrinfo",
    "socket.gethostbyaddr",
    "socket.gethostbyname",
    "socket.getnameinfo",
    "socket.sendmsg",
    "socket.sendto",
}


def reject_network(event, _args):
    if event in NETWORK_EVENTS:
        raise RuntimeError(f"Network access is disabled during verification ({event}).")


sys.addaudithook(reject_network)
