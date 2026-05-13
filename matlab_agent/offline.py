"""Process-local offline policy. The only permitted IP connections are loopback."""
import ipaddress
import os
import sys

_installed=False


def local_address(host):
    if isinstance(host,bytes):host=host.decode('ascii',errors='replace')
    if host=='localhost':return True
    try:return ipaddress.ip_address(host).is_loopback
    except (ValueError,TypeError):return False


def audit(event,args):
    if event=='socket.getaddrinfo' and args[0] is not None and not local_address(args[0]):
        raise OSError('Offline policy: external name resolution disabled')
    if event in ('socket.gethostbyname','socket.gethostbyaddr') and not local_address(args[0]):
        raise OSError('Offline policy: external name resolution disabled')
    if event in ('socket.connect','socket.sendto'):
        address=args[-1]
        if isinstance(address,tuple) and not local_address(address[0]):
            raise OSError('Offline policy: external connections disabled')


def enable_offline():
    global _installed
    for name in ('HF_HUB_OFFLINE','TRANSFORMERS_OFFLINE','HF_DATASETS_OFFLINE','HF_HUB_DISABLE_TELEMETRY','DO_NOT_TRACK'):
        os.environ[name]='1'
    os.environ['WANDB_MODE']='disabled'
    if not _installed:
        sys.addaudithook(audit);_installed=True
