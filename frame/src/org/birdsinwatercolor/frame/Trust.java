package org.birdsinwatercolor.frame;

import android.content.Context;
import android.net.http.SslCertificate;

import java.io.InputStream;
import java.net.URL;
import java.security.KeyStore;
import java.security.cert.Certificate;
import java.security.cert.CertificateFactory;
import java.util.Arrays;
import java.util.HashSet;
import java.util.Set;

import javax.net.ssl.HttpsURLConnection;
import javax.net.ssl.SSLContext;
import javax.net.ssl.SSLSocketFactory;
import javax.net.ssl.TrustManagerFactory;

/**
 * Android 6 trusts no certificate authority newer than 2015, so many sites (Wikipedia among
 * them, on Let's Encrypt) fail with an "untrusted" error. For those, Trust makes its own TLS
 * connection to the site, checked against an up-to-date list of authorities bundled in the app
 * (assets/cacerts.pem, from the build machine) and against the host name, and accepts the page
 * only if the site presents the very certificate the WebView saw.
 */
final class Trust {
    private static SSLSocketFactory factory;
    private static final Set<String> accepted = new HashSet<>();

    private static synchronized SSLSocketFactory factory(Context c) throws Exception {
        if (factory == null) {
            KeyStore ks = KeyStore.getInstance(KeyStore.getDefaultType());
            ks.load(null, null);
            try (InputStream in = c.getAssets().open("cacerts.pem")) {
                int i = 0;
                for (Certificate cert : CertificateFactory.getInstance("X.509").generateCertificates(in))
                    ks.setCertificateEntry("ca" + i++, cert);
            }
            TrustManagerFactory tmf = TrustManagerFactory.getInstance(TrustManagerFactory.getDefaultAlgorithm());
            tmf.init(ks);
            SSLContext ctx = SSLContext.getInstance("TLS");
            ctx.init(null, tmf.getTrustManagers(), null);
            factory = ctx.getSocketFactory();
        }
        return factory;
    }

    /** Blocking (it connects to the site): call it off the main thread. */
    static boolean check(Context c, String host, SslCertificate seen) {
        byte[] der = SslCertificate.saveState(seen).getByteArray("x509-certificate");
        if (host == null || der == null) return false;
        String key = host + ":" + Arrays.hashCode(der);
        synchronized (accepted) { if (accepted.contains(key)) return true; }
        HttpsURLConnection conn = null;
        try {
            conn = (HttpsURLConnection) new URL("https://" + host + "/").openConnection();
            conn.setSSLSocketFactory(factory(c));  // the default host name check still applies
            conn.setRequestMethod("HEAD");
            conn.setInstanceFollowRedirects(false);
            conn.setConnectTimeout(10_000);
            conn.setReadTimeout(10_000);
            conn.connect();
            if (!Arrays.equals(conn.getServerCertificates()[0].getEncoded(), der)) return false;
            synchronized (accepted) { accepted.add(key); }
            return true;
        } catch (Exception e) {
            return false;
        } finally {
            if (conn != null) conn.disconnect();
        }
    }

    private Trust() {}
}
