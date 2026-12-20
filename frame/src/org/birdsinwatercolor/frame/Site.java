package org.birdsinwatercolor.frame;

import android.content.Context;
import android.net.Uri;
import android.webkit.WebResourceRequest;
import android.webkit.WebResourceResponse;

import java.io.File;
import java.io.FileInputStream;
import java.io.IOException;
import java.io.InputStream;
import java.util.HashMap;
import java.util.Map;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/** Serves the static site, pushed to the phone's storage, under a private https origin. */
final class Site {
    static final String HOST = "appassets.androidplatform.net";
    static final String ORIGIN = "https://" + HOST + "/";
    static final String JOURNAL = ORIGIN + "journal.html";

    private static final Map<String, String> TYPES = new HashMap<>();
    static {
        TYPES.put("html", "text/html");
        TYPES.put("css", "text/css");
        TYPES.put("js", "application/javascript");
        TYPES.put("json", "application/json");
        TYPES.put("webp", "image/webp");
        TYPES.put("jpg", "image/jpeg");
        TYPES.put("png", "image/png");
        TYPES.put("svg", "image/svg+xml");
        TYPES.put("mp3", "audio/mpeg");
        TYPES.put("woff2", "font/woff2");
        TYPES.put("txt", "text/plain");
    }
    private static final Pattern RANGE = Pattern.compile("bytes=(\\d+)-(\\d*)");

    /** Where install.sh pushes site/: /sdcard/Android/data/org.birdsinwatercolor.frame/files/site */
    static File root(Context c) {
        return new File(c.getExternalFilesDir(null), "site");
    }

    static boolean ours(Uri u) {
        return HOST.equals(u.getHost());
    }

    static WebResourceResponse serve(File root, WebResourceRequest req) {
        Uri u = req.getUrl();
        if (!ours(u)) return null;
        String path = u.getPath();
        if (path == null || path.equals("/")) path = "/index.html";
        try {
            File f = new File(root, path).getCanonicalFile();
            if (!f.getPath().startsWith(root.getCanonicalPath() + File.separator) || !f.isFile())
                return status(404, "Not Found");
            String name = f.getName(), ext = name.substring(name.lastIndexOf('.') + 1);
            String type = TYPES.containsKey(ext) ? TYPES.get(ext) : "application/octet-stream";
            long size = f.length();
            Map<String, String> headers = new HashMap<>();
            headers.put("Accept-Ranges", "bytes");
            headers.put("Cache-Control", "no-cache");
            InputStream in = new FileInputStream(f);
            // the audio element asks for byte ranges when it seeks or loops
            String range = req.getRequestHeaders().get("Range");
            Matcher m = range == null ? null : RANGE.matcher(range);
            if (m != null && m.matches()) {
                long from = Long.parseLong(m.group(1));
                long to = m.group(2).isEmpty() ? size - 1 : Math.min(Long.parseLong(m.group(2)), size - 1);
                if (from > to) { in.close(); return status(416, "Range Not Satisfiable"); }
                long skipped = 0;
                while (skipped < from) skipped += in.skip(from - skipped);
                headers.put("Content-Range", "bytes " + from + "-" + to + "/" + size);
                headers.put("Content-Length", String.valueOf(to - from + 1));
                return new WebResourceResponse(type, null, 206, "Partial Content", headers, new Limited(in, to - from + 1));
            }
            headers.put("Content-Length", String.valueOf(size));
            return new WebResourceResponse(type, null, 200, "OK", headers, in);
        } catch (IOException e) {
            return status(500, "Internal Server Error");
        }
    }

    private static WebResourceResponse status(int code, String reason) {
        return new WebResourceResponse("text/plain", "utf-8", code, reason, new HashMap<String, String>(),
                new java.io.ByteArrayInputStream(new byte[0]));
    }

    /** An InputStream that stops after n bytes. */
    private static final class Limited extends java.io.FilterInputStream {
        private long left;
        Limited(InputStream in, long n) { super(in); left = n; }
        @Override public int read() throws IOException {
            if (left <= 0) return -1;
            int b = super.read();
            if (b >= 0) left--;
            return b;
        }
        @Override public int read(byte[] buf, int off, int len) throws IOException {
            if (left <= 0) return -1;
            int n = super.read(buf, off, (int) Math.min(len, left));
            if (n > 0) left -= n;
            return n;
        }
    }

    private Site() {}
}
