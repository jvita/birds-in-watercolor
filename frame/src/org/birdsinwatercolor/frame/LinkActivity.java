package org.birdsinwatercolor.frame;

import android.annotation.SuppressLint;
import android.app.Activity;
import android.graphics.Typeface;
import android.net.Uri;
import android.net.http.SslError;
import android.os.Bundle;
import android.util.TypedValue;
import android.view.Gravity;
import android.view.View;
import android.webkit.SslErrorHandler;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.LinearLayout;
import android.widget.TextView;

/** A reference page (photo, recording, article). Links can be followed; there is no address bar. */
public class LinkActivity extends Activity {
    private WebView web;

    @SuppressLint("SetJavaScriptEnabled")
    @Override protected void onCreate(Bundle state) {
        super.onCreate(state);
        LinearLayout page = new LinearLayout(this);
        page.setOrientation(LinearLayout.VERTICAL);

        TextView back = new TextView(this);
        back.setText("\u2190  back to the journal");
        back.setTextSize(TypedValue.COMPLEX_UNIT_SP, 18);
        back.setTypeface(Typeface.create(Typeface.SERIF, Typeface.ITALIC));
        back.setTextColor(0xff3b2f26);
        back.setBackgroundColor(0xfff1e6cf);
        back.setGravity(Gravity.CENTER_VERTICAL);
        int pad = (int) TypedValue.applyDimension(TypedValue.COMPLEX_UNIT_DIP, 14, getResources().getDisplayMetrics());
        back.setPadding(pad, pad, pad, pad);
        back.setOnClickListener(new View.OnClickListener() {
            @Override public void onClick(View v) { finish(); }
        });
        page.addView(back, new LinearLayout.LayoutParams(LinearLayout.LayoutParams.MATCH_PARENT,
                LinearLayout.LayoutParams.WRAP_CONTENT));

        web = new WebView(this);
        web.getSettings().setJavaScriptEnabled(true);
        web.getSettings().setDomStorageEnabled(true);
        web.setWebViewClient(new WebViewClient() {  // follow links here, never in another app
            @Override public void onReceivedSslError(WebView v, final SslErrorHandler h, final SslError e) {
                if (e.getPrimaryError() != SslError.SSL_UNTRUSTED) { h.cancel(); return; }
                final String host = Uri.parse(e.getUrl()).getHost();
                new Thread(new Runnable() {
                    @Override public void run() {
                        final boolean ok = Trust.check(LinkActivity.this, host, e.getCertificate());
                        runOnUiThread(new Runnable() {
                            @Override public void run() { if (ok) h.proceed(); else h.cancel(); }
                        });
                    }
                }).start();
            }
        });
        page.addView(web, new LinearLayout.LayoutParams(LinearLayout.LayoutParams.MATCH_PARENT, 0, 1));
        setContentView(page);
        web.loadUrl(getIntent().getDataString());
    }

    @Override public void onBackPressed() {
        if (web.canGoBack()) web.goBack();
        else finish();
    }

    @Override protected void onDestroy() {
        web.destroy();
        super.onDestroy();
    }
}
