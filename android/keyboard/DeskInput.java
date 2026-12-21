package io.droiddesk.keyboard;

import android.inputmethodservice.InputMethodService;
import android.net.LocalServerSocket;
import android.net.LocalSocket;
import android.os.Handler;
import android.os.Looper;
import android.view.inputmethod.InputConnection;
import java.io.DataInputStream;
import java.io.IOException;
import java.util.concurrent.FutureTask;
import java.util.concurrent.Callable;
import java.util.concurrent.TimeUnit;

/** Write-only IME. No network, clipboard, logging or text reads from the editor. */
public final class DeskInput extends InputMethodService {
    // Android can recreate the IME in the same process before an old accept() returns.
    // Keep one listener per process and only resolve the current editor on the UI thread.
    private static DeskInput active;
    private static LocalServerSocket server;
    private static final Handler ui = new Handler(Looper.getMainLooper());

    @Override public boolean onEvaluateInputViewShown() { return false; }

    @Override public void onCreate() {
        super.onCreate();
        active = this;
        if (server == null) listen();
    }

    private static void listen() {
        try {
            server = new LocalServerSocket(Client.ADDRESS);
        } catch (IOException e) { return; }
        new Thread("desk-input") {
            @Override public void run() {
                while (true) {
                    LocalSocket peer;
                    try { peer=server.accept(); } catch (IOException e) { return; }
                    try {
                        if (peer.getPeerCredentials().getUid()!=0) continue;
                        peer.setSoTimeout(2500);
                        DataInputStream in=new DataInputStream(peer.getInputStream());
                        int length=in.readInt();
                        if (length<1 || length>8192) continue;
                        byte[] bytes=new byte[length];
                        in.readFully(bytes);
                        final String value=new String(bytes,"UTF-8");
                        FutureTask<Integer> work=new FutureTask<>(new Callable<Integer>() {
                            @Override public Integer call() {
                                if (active==null || !active.getCurrentInputStarted()) return 0;
                                InputConnection editor=active.getCurrentInputConnection();
                                if (editor==null) return 0;
                                return editor.commitText(value,1) ? 1 : 2;
                            }
                        });
                        ui.post(work);
                        try { peer.getOutputStream().write(work.get(2,TimeUnit.SECONDS)); }
                        finally { work.cancel(false); }
                    } catch (Exception ignored) {
                    } finally { try {peer.close();} catch (IOException ignored) {} }
                }
            }
        }.start();
    }

    @Override public void onDestroy() {
        if (active==this) active=null;
        super.onDestroy();
    }
}
