"""What the desktop link needs from the phone itself: the keystore to keep the
key in, and Android's crypto, since Python here has no such package."""
from app.phone_link import host, wire


def install() -> None:
    from com.chaquo.python import Python
    from com.sd.budgetdashboard import GoogleAuth, KeyVault, LinkCrypto
    from android.os import Build

    context = Python.getPlatform().getApplication()

    class Store:
        load = staticmethod(lambda: _text(KeyVault.load(context, KeyVault.LINK)))
        save = staticmethod(lambda text: KeyVault.save(context, KeyVault.LINK, text))
        clear = staticmethod(lambda: KeyVault.delete(context, KeyVault.LINK))

    class Crypto:
        @staticmethod
        def new_key():
            pair = LinkCrypto.newKey()
            return pair, bytes(LinkCrypto.publicKey(pair))

        shared = staticmethod(lambda pair, peer: bytes(LinkCrypto.shared(pair, peer)))
        x25519_public = staticmethod(lambda private: bytes(LinkCrypto.x25519Public(private)))
        x25519 = staticmethod(lambda private, peer: bytes(LinkCrypto.x25519(private, peer)))
        seal = staticmethod(lambda key, nonce, data, context: bytes(LinkCrypto.seal(key, nonce, data, context)))
        open = staticmethod(lambda key, nonce, data, context: bytes(LinkCrypto.open(key, nonce, data, context)))

    import viewers
    viewers._save_readers = lambda text: KeyVault.save(context, KeyVault.READERS, text)
    viewers._google_token = lambda: _text(GoogleAuth.token(context))
    import threading
    from app.phone_link import queue
    queue.has_inbox = viewers.has_inbox
    queue.on_sent = lambda: threading.Thread(target=viewers.post_inbox, name="post-inbox", daemon=True).start()
    wire.use_crypto(Crypto)
    host.setup(Store, lambda: f"{Build.MODEL}", readers=viewers.Readers)


def _text(value):
    return None if value is None else str(value)
