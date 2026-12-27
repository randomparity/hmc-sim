"""Run with python -m hmc_sim; credentials and TLS material stay in files."""

import argparse
import ipaddress
import json
import ssl
import sys
from pathlib import Path

from .jobs import SCENARIOS
from .server import Server


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--host', default='127.0.0.1')
    parser.add_argument('--port', required=True, type=int)
    parser.add_argument('--cert', required=True)
    parser.add_argument('--key', required=True)
    parser.add_argument('--credentials', required=True)
    parser.add_argument('--scenario', choices=SCENARIOS, default='success')
    args = parser.parse_args()
    try:
        address = ipaddress.ip_address(args.host)
        if not address.is_loopback or not 0 <= args.port <= 65535:
            raise ValueError
    except ValueError:
        parser.exit(2, 'startup: use a loopback IP literal and port 0..65535\n')
    try:
        with Path(args.credentials).open('rb') as stream:
            raw = stream.read(4097)
        if len(raw) > 4096:
            raise ValueError
        credentials = json.loads(raw)
        if (not isinstance(credentials, dict) or set(credentials) != {'user', 'password'}
                or not all(isinstance(value, str) and value for value in credentials.values())):
            raise ValueError
        credentials = {key: value.encode('utf-8') for key, value in credentials.items()}
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.minimum_version = ssl.TLSVersion.TLSv1_2
        context.load_cert_chain(args.cert, args.key, password=lambda: '')
        server = Server((str(address), args.port), context, credentials, scenario=args.scenario)
    except (OSError, ValueError, TypeError, RecursionError):
        parser.exit(2, 'startup: check readable certificate/key, credentials JSON and free port\n')
    with server:
        print(json.dumps({'event': 'ready', 'port': server.server_address[1]}), flush=True)
        try:
            server.serve_forever(poll_interval=0.1)
        except KeyboardInterrupt:
            pass
    return 0


if __name__ == '__main__':
    sys.exit(main())
