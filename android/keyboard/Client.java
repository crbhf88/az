package io.droiddesk.keyboard;

import android.net.LocalSocket;
import android.net.LocalSocketAddress;
import java.io.ByteArrayOutputStream;
import java.io.DataOutputStream;
import java.io.IOException;

/** Called through app_process. The payload is read only from stdin. */
public final class Client {
    static final String ADDRESS="io.droiddesk.keyboard.input.v1";
    public static void main(String[] args) throws Exception {
        int uid=Integer.parseInt(args[0]);
        ByteArrayOutputStream buf=new ByteArrayOutputStream();
        byte[] bytes=new byte[1024];
        int n;
        while ((n=System.in.read(bytes))!=-1) {
            buf.write(bytes,0,n);
            if (buf.size()>8192) System.exit(2);
        }
        for (int tries=0;tries<30;tries++) {
            LocalSocket peer=new LocalSocket();
            try {
                try { peer.connect(new LocalSocketAddress(ADDRESS)); }
                catch(IOException e) { Thread.sleep(70); continue; }
                if (peer.getPeerCredentials().getUid()!=uid) System.exit(3);
                peer.setSoTimeout(3000);
                DataOutputStream out=new DataOutputStream(peer.getOutputStream());
                out.writeInt(buf.size());
                out.write(buf.toByteArray());
                out.flush();
                int result=peer.getInputStream().read();
                if (result==1) { System.out.println("COMMITTED"); return; }
                if (result!=0) System.exit(4);
                Thread.sleep(70);
            } finally { peer.close(); }
        }
        System.exit(5);
    }
}
