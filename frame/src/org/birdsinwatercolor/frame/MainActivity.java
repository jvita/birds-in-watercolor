package org.birdsinwatercolor.frame;

import android.annotation.SuppressLint;
import android.app.Activity;
import android.app.ActivityManager;
import android.content.Intent;
import android.media.AudioManager;
import android.os.Bundle;
import android.os.Handler;
import android.view.View;
import android.view.WindowManager;
import android.webkit.WebResourceRequest;
import android.webkit.WebResourceResponse;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;

import java.io.File;
import java.util.Calendar;

/** The journal, full screen. */
public class MainActivity extends Activity {
    static final String UNLOCK = "org.birdsinwatercolor.frame.UNLOCK";
    // hooks in journal.html: silence the song while the screen is off, pick it up again after
    private static final String PAUSE = "dispatchEvent(new Event('birds:pause'))";
    private static final String RESUME = "dispatchEvent(new Event('birds:resume'))";

    private WebView web;
    private final Handler clock = new Handler();
    private String shown;  // the day and part of day the journal was opened on

    @SuppressLint("SetJavaScriptEnabled")
    @Override protected void onCreate(Bundle state) {
        super.onCreate(state);
        getWindow().addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON
                | WindowManager.LayoutParams.FLAG_SHOW_WHEN_LOCKED
                | WindowManager.LayoutParams.FLAG_DISMISS_KEYGUARD);
        setVolumeControlStream(AudioManager.STREAM_MUSIC);
        Kiosk.lock(this);

        WebView.setWebContentsDebuggingEnabled(true);  // inspectable only over the USB cable (adb)
        final File root = Site.root(this);
        web = new WebView(this);
        web.setBackgroundColor(0xff1c1611);
        WebSettings s = web.getSettings();
        s.setJavaScriptEnabled(true);
        s.setDomStorageEnabled(true);
        s.setMediaPlaybackRequiresUserGesture(false);  // the song starts by itself, as on a desktop visit
        s.setAllowFileAccess(false);
        s.setAllowContentAccess(false);
        web.setWebViewClient(new WebViewClient() {
            @Override public WebResourceResponse shouldInterceptRequest(WebView v, WebResourceRequest r) {
                return Site.serve(root, r);
            }
            @SuppressWarnings("deprecation")
            @Override public boolean shouldOverrideUrlLoading(WebView v, String url) {
                if (Site.ours(android.net.Uri.parse(url))) return false;
                startActivity(new Intent(MainActivity.this, LinkActivity.class).setData(android.net.Uri.parse(url)));
                return true;
            }
        });
        setContentView(web);
        openToday();
    }

    private static String slot() {
        Calendar c = Calendar.getInstance();
        int h = c.get(Calendar.HOUR_OF_DAY);  // same split as journal.html: before noon, before 5 pm, after
        return c.get(Calendar.YEAR) + "-" + c.get(Calendar.DAY_OF_YEAR) + "/" + (h < 12 ? 0 : h < 17 ? 1 : 2);
    }

    private void openToday() {
        shown = slot();
        web.loadUrl(Site.JOURNAL);
    }

    /** Morning, afternoon and evening each bring the next bird, as a frame should. */
    private final Runnable tick = new Tick();

    private final class Tick implements Runnable {
        @Override public void run() {
            if (!slot().equals(shown)) openToday();
            clock.postDelayed(this, 30_000);
        }
    }

    @Override protected void onResume() {
        super.onResume();
        pin();
        web.onResume();
        if (!slot().equals(shown)) openToday();
        else web.evaluateJavascript(RESUME, null);
        clock.postDelayed(tick, 30_000);
    }

    /** Pins the journal to the screen. Android refuses while the task isn't in front yet
     *  (as just after an update), so this runs again when the window gets focus. */
    private void pin() {
        if (!Kiosk.owner(this)) return;
        ActivityManager am = (ActivityManager) getSystemService(ACTIVITY_SERVICE);
        if (am.getLockTaskModeState() != ActivityManager.LOCK_TASK_MODE_NONE) return;
        try { startLockTask(); } catch (RuntimeException notYet) {}
    }

    @Override protected void onPause() {
        clock.removeCallbacks(tick);
        web.evaluateJavascript(PAUSE, null);
        web.onPause();
        super.onPause();
    }

    @Override protected void onNewIntent(Intent i) {
        super.onNewIntent(i);
        if (UNLOCK.equals(i.getAction())) {
            Kiosk.release(this);
            try { stopLockTask(); } catch (RuntimeException ignored) {}
        }
    }

    @Override public void onWindowFocusChanged(boolean focus) {
        super.onWindowFocusChanged(focus);
        if (focus) pin();
        if (focus) web.setSystemUiVisibility(View.SYSTEM_UI_FLAG_IMMERSIVE_STICKY
                | View.SYSTEM_UI_FLAG_FULLSCREEN | View.SYSTEM_UI_FLAG_HIDE_NAVIGATION
                | View.SYSTEM_UI_FLAG_LAYOUT_FULLSCREEN | View.SYSTEM_UI_FLAG_LAYOUT_HIDE_NAVIGATION
                | View.SYSTEM_UI_FLAG_LAYOUT_STABLE);
    }

    @Override public void onBackPressed() {
        if (web.canGoBack()) web.goBack();  // never leaves the journal
    }

    @Override protected void onDestroy() {
        web.destroy();
        super.onDestroy();
    }
}
