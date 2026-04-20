import argparse
import socket


def parse_mac_bytes(mac_address: str) -> bytes:
    cleaned = mac_address.replace("-", "").replace(":", "").strip()
    if len(cleaned) != 12:
        raise ValueError("invalid MAC address")
    return bytes.fromhex(cleaned)


def send_magic_packet(mac_address: str, broadcast_ip: str, port: int) -> None:
    mac = parse_mac_bytes(mac_address)
    payload = b"\xff" * 6 + mac * 16
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        sock.sendto(payload, (broadcast_ip, port))


def main() -> None:
    parser = argparse.ArgumentParser(description="Send Wake-on-LAN magic packet")
    parser.add_argument("mac")
    parser.add_argument("--broadcast", default="255.255.255.255")
    parser.add_argument("--port", type=int, default=9)
    args = parser.parse_args()
    send_magic_packet(args.mac, args.broadcast, args.port)
    print(f"sent magic packet to {args.mac} via {args.broadcast}:{args.port}")


if __name__ == "__main__":
    main()
