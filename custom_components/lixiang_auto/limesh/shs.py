"""Authenticated SHS session for the relay transport."""

from __future__ import annotations

import hashlib
import hmac
from dataclasses import dataclass

from nacl.bindings import (
    crypto_scalarmult,
    crypto_secretbox_easy,
    crypto_secretbox_open_easy,
    crypto_sign_ed25519_pk_to_curve25519,
    crypto_sign_ed25519_sk_to_curve25519,
)
from nacl.exceptions import CryptoError
from nacl.public import PrivateKey
from nacl.signing import SigningKey, VerifyKey


ZERO_NONCE = b"\x00" * 24


class ShsError(Exception):
    pass


def crypto_auth(key: bytes, message: bytes) -> bytes:
    """libsodium crypto_auth: HMAC-SHA-512 truncated to 256 bits."""
    if len(key) != 32:
        raise ValueError("application/auth key must be 32 bytes")
    return hmac.new(key, message, hashlib.sha512).digest()[:32]


def sha256(data: bytes) -> bytes:
    return hashlib.sha256(data).digest()


@dataclass
class ShsState:
    shared: bytes | None = None
    shared_hash: bytes | None = None
    a_bob: bytes | None = None
    box_key_auth: bytes | None = None
    client_hello_plaintext: bytes | None = None


class ShsClient:
    """Client half of LiMesh's JWT-augmented Secret Handshake.

    Parameters are raw 32-byte keys / Ed25519 objects, directly matching the
    fields in the reference ``ShsClient``.  Use ``client_challenge()``,
    ``accept_server_challenge()``, ``create_auth()`` and
    ``accept_server_accept()`` in that order.
    """

    def __init__(
        self,
        app_key: bytes,
        server_ed25519_pub: bytes,
        identity: SigningKey | None = None,
        ephemeral: PrivateKey | None = None,
        jwt: bytes = b"",
    ) -> None:
        if len(app_key) != 32:
            raise ValueError("app_key must be 32 bytes")
        self.app_key = bytes(app_key)
        self.server_ed25519_pub = bytes(server_ed25519_pub)
        if len(self.server_ed25519_pub) != 32:
            raise ValueError("server_ed25519_pub must be 32 bytes")
        self.identity = identity or SigningKey.generate()
        self.ephemeral = ephemeral or PrivateKey.generate()
        self.jwt = bytes(jwt)
        self.state = ShsState()
        self._server_ephemeral_pub: bytes | None = None
        self._local_challenge_hmac = crypto_auth(
            self.app_key, bytes(self.ephemeral.public_key)
        )
        self._remote_challenge_hmac: bytes | None = None
        self._final_box_key: bytes | None = None
        self._server_accept_verified = False

    # -- step 1: client challenge (64 bytes) -----------------------------
    def client_challenge(self) -> bytes:
        return self._local_challenge_hmac + bytes(self.ephemeral.public_key)

    # -- step 2: server challenge (64 bytes) -----------------------------
    def accept_server_challenge(self, data: bytes) -> None:
        if len(data) != 64:
            raise ShsError(f"server challenge must be 64 bytes, got {len(data)}")
        sent_hmac, server_eph_pub = data[:32], data[32:]
        expected = crypto_auth(self.app_key, server_eph_pub)
        if not hmac.compare_digest(sent_hmac, expected):
            raise ShsError("server challenge HMAC mismatch")
        self._server_ephemeral_pub = server_eph_pub
        self._remote_challenge_hmac = expected

        shared = crypto_scalarmult(bytes(self.ephemeral), bytes(server_eph_pub))
        server_curve = crypto_sign_ed25519_pk_to_curve25519(self.server_ed25519_pub)
        a_bob = crypto_scalarmult(bytes(self.ephemeral), bytes(server_curve))
        self.state.shared = shared
        self.state.shared_hash = sha256(shared)
        self.state.a_bob = a_bob
        self.state.box_key_auth = sha256(self.app_key + shared + a_bob)

    # -- step 3: client auth (standard 112 + len(jwt) bytes) --------------
    def create_auth(self, jwt: bytes | None = None) -> bytes:
        if self.state.shared is None or self.state.a_bob is None:
            raise ShsError("call accept_server_challenge first")
        jwt = self.jwt if jwt is None else bytes(jwt)
        message = self.app_key + self.server_ed25519_pub + self.state.shared_hash
        signature = self.identity.sign(message).signature
        assert self.state.box_key_auth is not None
        plaintext = signature + bytes(self.identity.verify_key) + jwt
        self.state.client_hello_plaintext = plaintext
        return crypto_secretbox_easy(plaintext, ZERO_NONCE, self.state.box_key_auth)

    # -- step 4: server accept (80 bytes) ---------------------------------
    def _final_key(self) -> bytes:
        if self._final_box_key is not None:
            return self._final_box_key
        if self.state.shared is None or self.state.a_bob is None:
            raise ShsError("handshake precondition missing")
        if self._server_ephemeral_pub is None:
            raise ShsError("server challenge missing")
        curve_priv = crypto_sign_ed25519_sk_to_curve25519(
            bytes(self.identity) + bytes(self.identity.verify_key)
        )
        b_alice = crypto_scalarmult(bytes(curve_priv), self._server_ephemeral_pub)
        self._final_box_key = sha256(
            self.app_key + self.state.shared + self.state.a_bob + b_alice
        )
        return self._final_box_key

    def accept_server_accept(self, data: bytes) -> None:
        if len(data) != 80:
            raise ShsError(f"server accept must be 80 bytes, got {len(data)}")
        try:
            signature = crypto_secretbox_open_easy(data, ZERO_NONCE, self._final_key())
        except CryptoError as err:
            raise ShsError("cannot decrypt server accept") from err
        if self.state.client_hello_plaintext is None:
            raise ShsError("create_auth must be called first")
        # verify_ack uses: appKey || client_hello_plaintext ||
        # shared_hash.  In LiMesh the client hello contains signature(64) ||
        # client public key(32) || JWT, and the *whole* string (including the
        # JWT extension) enters the Ed25519 verification message.  The earlier
        # [:96] truncation was wrong for the JWT-augmented handshake.
        signed = (
            self.app_key + self.state.client_hello_plaintext + self.state.shared_hash
        )
        try:
            VerifyKey(self.server_ed25519_pub).verify(signed, signature)
        except Exception as err:  # nacl.exceptions.BadSignatureError
            raise ShsError("server accept signature mismatch") from err
        self._server_accept_verified = True

    def session_keys(self) -> dict[str, bytes]:
        """Final boxstream keys, mirroring PySecretHandshake.get_box_keys."""
        final = hashlib.sha256(self._final_key()).digest()
        return {
            "shared_secret": final,
            "encrypt_key": hashlib.sha256(final + self.server_ed25519_pub).digest(),
            "decrypt_key": hashlib.sha256(
                final + bytes(self.identity.verify_key)
            ).digest(),
            "encrypt_nonce": (self._remote_challenge_hmac or b"")[:24],
            "decrypt_nonce": self._local_challenge_hmac[:24],
        }
