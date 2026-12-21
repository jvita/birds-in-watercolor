package org.birdsinwatercolor.frame;

import android.app.admin.DevicePolicyManager;
import android.content.ComponentName;
import android.content.Context;
import android.content.Intent;
import android.content.IntentFilter;
import android.content.SharedPreferences;
import android.content.pm.ResolveInfo;
import android.provider.Settings;

import java.util.HashSet;
import java.util.Set;

/**
 * Turns the phone into a frame for the journal. Works only once the app is the device owner
 * (install.sh: "adb shell dpm set-device-owner org.birdsinwatercolor.frame/.Admin").
 */
final class Kiosk {
    private static final String HIDDEN = "hidden";
    /** Background apps with no icon that would still pop up over the journal. Sprint's
     *  update client retries its dialog every 5 seconds forever, blocked by the kiosk. */
    private static final String[] NAGS = {"com.redbend.vdmc"};

    static DevicePolicyManager dpm(Context c) {
        return (DevicePolicyManager) c.getSystemService(Context.DEVICE_POLICY_SERVICE);
    }

    static boolean owner(Context c) {
        return dpm(c).isDeviceOwnerApp(c.getPackageName());
    }

    static void lock(Context c) {
        if (!owner(c)) return;
        DevicePolicyManager dpm = dpm(c);
        ComponentName admin = new ComponentName(c, Admin.class);
        String me = c.getPackageName();
        dpm.setLockTaskPackages(admin, new String[]{me});
        // the journal is the home screen: the home button and a reboot both land on it
        IntentFilter home = new IntentFilter(Intent.ACTION_MAIN);
        home.addCategory(Intent.CATEGORY_HOME);
        home.addCategory(Intent.CATEGORY_DEFAULT);
        dpm.addPersistentPreferredActivity(admin, home, new ComponentName(c, MainActivity.class));
        dpm.setKeyguardDisabled(admin, true);      // the power button wakes straight to the journal
        dpm.setStatusBarDisabled(admin, true);     // no notification shade or quick settings
        dpm.setGlobalSetting(admin, Settings.Global.STAY_ON_WHILE_PLUGGED_IN, "7");  // AC, USB, wireless
        // hide every other app that has an icon; the list is kept so Unlock can bring them back
        SharedPreferences prefs = prefs(c);
        Set<String> hidden = new HashSet<>(prefs.getStringSet(HIDDEN, new HashSet<String>()));
        Intent launcher = new Intent(Intent.ACTION_MAIN).addCategory(Intent.CATEGORY_LAUNCHER);
        for (ResolveInfo r : c.getPackageManager().queryIntentActivities(launcher, 0)) {
            String p = r.activityInfo.packageName;
            if (!p.equals(me) && dpm.setApplicationHidden(admin, p, true)) hidden.add(p);
        }
        for (String p : NAGS) if (dpm.setApplicationHidden(admin, p, true)) hidden.add(p);
        prefs.edit().putStringSet(HIDDEN, hidden).apply();
    }

    /** Undoes lock() and gives up device ownership, leaving an ordinary phone. */
    static void release(Context c) {
        if (!owner(c)) return;
        DevicePolicyManager dpm = dpm(c);
        ComponentName admin = new ComponentName(c, Admin.class);
        for (String p : prefs(c).getStringSet(HIDDEN, new HashSet<String>()))
            dpm.setApplicationHidden(admin, p, false);
        prefs(c).edit().remove(HIDDEN).apply();
        dpm.clearPackagePersistentPreferredActivities(admin, c.getPackageName());
        dpm.setKeyguardDisabled(admin, false);
        dpm.setStatusBarDisabled(admin, false);
        dpm.setGlobalSetting(admin, Settings.Global.STAY_ON_WHILE_PLUGGED_IN, "0");
        dpm.setLockTaskPackages(admin, new String[0]);
        dpm.clearDeviceOwnerApp(c.getPackageName());
    }

    private static SharedPreferences prefs(Context c) {
        return c.getSharedPreferences("kiosk", Context.MODE_PRIVATE);
    }

    private Kiosk() {}
}
