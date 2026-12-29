"""HTTPS para iPhone y navegadores: una autoridad propia del local y un certificado para las IP actuales.

La autoridad solo puede firmar direcciones de redes privadas, así instalarla no habilita sitios de Internet.
"""
import datetime
import ipaddress
from pathlib import Path

NETWORKS = ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "169.254.0.0/16", "127.0.0.0/8")


def ensure(folder: Path, ips: list):
    """Devuelve (certificado, clave) o None si no se puede usar HTTPS en este equipo."""
    try:
        from cryptography import x509
        from cryptography.hazmat.backends import default_backend
        from cryptography.hazmat.primitives import hashes, serialization
        from cryptography.hazmat.primitives.asymmetric import rsa
        from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID
    except ImportError:
        return None
    folder.mkdir(parents=True, exist_ok=True)
    now = datetime.datetime.utcnow()
    day = datetime.timedelta(days=1)

    def new_key():
        return rsa.generate_private_key(public_exponent=65537, key_size=2048, backend=default_backend())

    def pem(key):
        return key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                 serialization.NoEncryption())

    def name(text):
        return x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, text)])

    def certificate(subject, issuer, public, signer, days, extensions):
        b = (x509.CertificateBuilder().subject_name(subject).issuer_name(issuer).public_key(public)
             .serial_number(x509.random_serial_number()).not_valid_before(now - day).not_valid_after(now + days * day))
        for value, critical in extensions:
            b = b.add_extension(value, critical)
        return b.sign(signer, hashes.SHA256(), default_backend())

    ca_file, ca_key_file = folder / "ca.crt", folder / "ca.key"
    if ca_file.is_file() and ca_key_file.is_file():
        ca = x509.load_pem_x509_certificate(ca_file.read_bytes(), default_backend())
        ca_key = serialization.load_pem_private_key(ca_key_file.read_bytes(), None, default_backend())
    else:
        ca_key = new_key()
        allowed = [x509.IPAddress(ipaddress.ip_network(n)) for n in NETWORKS] + [x509.DNSName("localhost")]
        ca = certificate(name("Pedidos - local"), name("Pedidos - local"), ca_key.public_key(), ca_key, 3650, [
            (x509.BasicConstraints(ca=True, path_length=0), True),
            (x509.KeyUsage(False, False, False, False, False, True, True, False, False), True),
            (x509.NameConstraints(allowed, None), True),
        ])
        ca_key_file.write_bytes(pem(ca_key))
        ca_key_file.chmod(0o600)
        ca_file.write_bytes(ca.public_bytes(serialization.Encoding.PEM))
    addresses = []
    for ip in ["127.0.0.1", *ips]:
        a = ipaddress.ip_address(ip)
        if any(a in ipaddress.ip_network(n) for n in NETWORKS):
            addresses.append(x509.IPAddress(a))
    key = new_key()
    cert = certificate(name("Pedidos - servidor"), ca.subject, key.public_key(), ca_key, 390, [
        (x509.BasicConstraints(ca=False, path_length=None), True),
        (x509.SubjectAlternativeName([x509.DNSName("localhost"), *addresses]), False),
        (x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]), False),
    ])
    cert_file, key_file = folder / "servidor.crt", folder / "servidor.key"
    cert_file.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    key_file.write_bytes(pem(key))
    key_file.chmod(0o600)
    return cert_file, key_file
