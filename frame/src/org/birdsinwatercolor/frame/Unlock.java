package org.birdsinwatercolor.frame;

import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.Intent;

/** adb shell am broadcast -a org.birdsinwatercolor.frame.UNLOCK: back to an ordinary phone. */
public class Unlock extends BroadcastReceiver {
    @Override public void onReceive(Context c, Intent i) {
        // lock task can only be left from the activity itself, which then calls Kiosk.release
        c.startActivity(new Intent(c, MainActivity.class).setAction(MainActivity.UNLOCK)
                .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK));
    }
}
