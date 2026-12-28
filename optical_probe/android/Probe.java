package org.itek.rawprobe;

import android.Manifest;
import android.app.Activity;
import android.content.pm.PackageManager;
import android.graphics.Color;
import android.graphics.ImageFormat;
import android.hardware.camera2.*;
import android.media.Image;
import android.media.ImageReader;
import android.os.*;
import android.util.Size;
import android.view.*;
import android.widget.*;
import java.io.*;
import java.nio.*;
import java.nio.file.Files;
import java.util.*;

import static android.hardware.camera2.CameraCharacteristics.*;

public final class Probe extends Activity {
    private final Handler main = new Handler(Looper.getMainLooper());
    private TextView status;
    private Button button;
    private Meter meter;

    @Override public void onCreate(Bundle state) {
        super.onCreate(state);
        LinearLayout layout = new LinearLayout(this);
        layout.setOrientation(LinearLayout.VERTICAL);
        layout.setGravity(Gravity.CENTER);
        layout.setBackgroundColor(Color.rgb(13, 19, 26));
        layout.setPadding(48, 96, 48, 96);
        TextView title = new TextView(this);
        title.setText("iTek  /  RAW");
        title.setTextSize(32);
        title.setTextColor(Color.rgb(106, 231, 197));
        layout.addView(title);
        status = new TextView(this);
        status.setTextSize(18);
        status.setGravity(Gravity.CENTER);
        status.setPadding(0, 60, 0, 60);
        status.setText("Punta la fotocamera posteriore al centro del monitor, a circa 20 cm.\n\n"
            + "Tieni il telefono fermo. Il PC riceve solo dati numerici. Nessuna foto salvata.");
        layout.addView(status);
        button = new Button(this);
        button.setText("Avvia sonda");
        button.setOnClickListener(v -> {
            if (meter != null) stop("Sonda ferma");
            else if (checkSelfPermission(Manifest.permission.CAMERA) == PackageManager.PERMISSION_GRANTED) start();
            else requestPermissions(new String[]{Manifest.permission.CAMERA}, 1);
        });
        layout.addView(button);
        setContentView(layout);
    }

    @Override public void onRequestPermissionsResult(int code, String[] p, int[] results) {
        super.onRequestPermissionsResult(code, p, results);
        if (code == 1 && results.length > 0 && results[0] == PackageManager.PERMISSION_GRANTED) start();
        else status.setText("Serve il permesso fotocamera. Premi Avvia per riprovare.");
    }

    @Override protected void onPause() {
        if (meter != null) stop("Sonda ferma");
        super.onPause();
    }

    private void stop(String reason) {
        if (meter != null) meter.close();
        meter = null;
        getWindow().clearFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
        button.setText("Avvia sonda");
        status.setText(reason);
    }

    private void start() {
        if (meter != null) return;
        getWindow().addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
        button.setText("Ferma");
        status.setText("Apertura sensore RAW…");
        meter = new Meter();
        meter.open();
    }

    // All camera callbacks run on the main looper. Only a central 256x256 crop is read.
    private final class Meter {
        final File request = new File(getFilesDir(), "request");
        final File reply = new File(getFilesDir(), "reply");
        final File ready = new File(getFilesDir(), "ready");
        CameraDevice device;
        CameraCaptureSession session;
        CameraCharacteristics caps;
        ImageReader reader;
        String token;
        double[] avg;
        boolean scan;
        int[] rows, columns;
        TotalCaptureResult meta;
        long timestamp, deadline;
        int clipped, white, iso, count;
        String pattern;

        void fail(String why) { if (meter == this) stop(why); }
        void close() {
            if (session != null) session.close();
            if (device != null) device.close();
            if (reader != null) reader.close();
            ready.delete();
            request.delete();
            reply.delete();
        }
        void open() {
            ready.delete();
            request.delete();
            reply.delete();
            try {
                CameraManager manager = getSystemService(CameraManager.class);
                caps = manager.getCameraCharacteristics("0");
                Size[] sizes = caps.get(SCALER_STREAM_CONFIGURATION_MAP).getOutputSizes(ImageFormat.RAW_SENSOR);
                Size size = Collections.max(Arrays.asList(sizes), Comparator.comparingInt(s -> s.getWidth()*s.getHeight()));
                pattern = new String[]{"RGGB","GRBG","GBRG","BGGR"}[caps.get(SENSOR_INFO_COLOR_FILTER_ARRANGEMENT)];
                iso = caps.get(SENSOR_INFO_SENSITIVITY_RANGE).getLower();
                white = caps.get(SENSOR_INFO_WHITE_LEVEL);
                reader = ImageReader.newInstance(size.getWidth(), size.getHeight(), ImageFormat.RAW_SENSOR, 2);
                reader.setOnImageAvailableListener(r -> {
                    if (meter != this) return;
                    try (Image image = r.acquireNextImage()) {
                        if (image != null) read(image);
                    } catch (Exception e) { fail("Errore lettura RAW " + e); }
                }, main);
                manager.openCamera("0", new CameraDevice.StateCallback() {
                    public void onOpened(CameraDevice d) {
                        if (meter != Meter.this) { d.close(); return; }
                        device = d;
                        configure();
                    }
                    public void onDisconnected(CameraDevice d) { d.close(); fail("Fotocamera scollegata"); }
                    public void onError(CameraDevice d, int err) { d.close(); fail("Errore fotocamera " + err); }
                }, main);
            } catch (Exception e) { fail("Sensore RAW non disponibile " + e); }
        }
        void configure() {
            try {
                device.createCaptureSession(Collections.singletonList(reader.getSurface()),
                    new CameraCaptureSession.StateCallback() {
                    public void onConfigured(CameraCaptureSession s) {
                        if (meter != Meter.this) { s.close(); return; }
                        session = s;
                        try {
                            ready.createNewFile();
                            status.setText("Pronta  ·  ISO " + iso + "  ·  " + pattern
                                + "\n\nResta qui e avvia itek-raw sul PC.\nArresto automatico dopo 3 minuti di inattività.");
                            idle();
                        } catch (IOException e) { fail(e.toString()); }
                    }
                    public void onConfigureFailed(CameraCaptureSession s) { fail("Configurazione RAW rifiutata"); }
                }, main);
            } catch (Exception e) { fail(e.toString()); }
        }
        void idle() {
            deadline = SystemClock.elapsedRealtime() + 180000;
            main.postDelayed(this::poll, 50);
        }
        void poll() {
            if (meter != this) return;
            if (SystemClock.elapsedRealtime() > deadline) { fail("Sonda ferma per inattività"); return; }
            if (!request.exists()) { main.postDelayed(this::poll, 50); return; }
            try {
                String[] args = new String(Files.readAllBytes(request.toPath())).trim().split(" ");
                request.delete();
                if (args[0].equals("stop")) { fail("Misura conclusa"); return; }
                token = args[0];
                scan = args.length == 3 && args[2].equals("scan");
                long exposure = Long.parseLong(args[1]);
                if (exposure < 200000 || exposure > 100000000) throw new IOException("Esposizione fuori gamma");
                CaptureRequest.Builder b = device.createCaptureRequest(CameraDevice.TEMPLATE_MANUAL);
                b.addTarget(reader.getSurface());
                b.set(CaptureRequest.CONTROL_MODE, CameraMetadata.CONTROL_MODE_OFF);
                b.set(CaptureRequest.CONTROL_AE_MODE, CameraMetadata.CONTROL_AE_MODE_OFF);
                b.set(CaptureRequest.CONTROL_AF_MODE, CameraMetadata.CONTROL_AF_MODE_OFF);
                b.set(CaptureRequest.LENS_FOCUS_DISTANCE, 0f);
                b.set(CaptureRequest.SENSOR_SENSITIVITY, scan ? 400 : iso);
                b.set(CaptureRequest.SENSOR_EXPOSURE_TIME, exposure);
                b.set(CaptureRequest.SENSOR_FRAME_DURATION, Math.max(100000000L, exposure + 20000000L));
                String pending = token;
                session.capture(b.build(), new CameraCaptureSession.CaptureCallback() {
                    public void onCaptureCompleted(CameraCaptureSession s, CaptureRequest q, TotalCaptureResult result) {
                        if (meter != Meter.this) return;
                        meta = result;
                        finishSample();
                    }
                    public void onCaptureFailed(CameraCaptureSession s, CaptureRequest q, CaptureFailure f) {
                        fail("Acquisizione fallita");
                    }
                }, main);
                main.postDelayed(() -> {
                    if (pending.equals(token)) fail("Timeout RAW");
                }, 6000);
            } catch (Exception e) { fail(e.toString()); }
        }
        void read(Image image) {
            Image.Plane plane = image.getPlanes()[0];
            ByteBuffer data = plane.getBuffer().order(ByteOrder.nativeOrder());
            int x0 = (image.getWidth()/2 - 128) & ~1, y0 = (image.getHeight()/2 - 128) & ~1;
            timestamp = image.getTimestamp();
            avg = new double[4];
            clipped = 0;
            for (int y=0; y<256; y++) {
                int base = (y+y0)*plane.getRowStride() + x0*plane.getPixelStride();
                for (int x=0; x<256; x++) {
                    int value = data.getShort(base + x*plane.getPixelStride()) & 65535;
                    if (value >= white - 8) clipped++;
                    avg[(y%2)*2 + x%2] += value / 16384.0;
                }
            }
            // Reduce the central sensor area to two one-dimensional green profiles.
            // No frame data or pixel coordinates leave the phone.
            if (scan) {
                rows = new int[512];
                columns = new int[512];
                for (int y=0; y<1024; y++) {
                    int base = (y+y0-384)*plane.getRowStride() + (x0-384)*plane.getPixelStride();
                    int start = pattern.charAt((y%2)*2)=='G' ? 0 : 1;
                    for (int x=start; x<1024; x+=2) {
                        if (Math.abs(x-512)>=64 && Math.abs(y-512)>=64) continue;
                        int value = data.getShort(base + x*plane.getPixelStride()) & 65535;
                        if (Math.abs(x-512)<64) rows[y/2] += value;
                        if (Math.abs(y-512)<64) columns[x/2] += value;
                    }
                }
            }
            finishSample();
        }
        void finishSample() {
            if (meta == null || avg == null) return;
            try {
                if (timestamp != meta.get(CaptureResult.SENSOR_TIMESTAMP)) throw new IOException("Timestamp RAW diverso");
                float[] black = meta.get(CaptureResult.SENSOR_DYNAMIC_BLACK_LEVEL);
                Integer limit = meta.get(CaptureResult.SENSOR_DYNAMIC_WHITE_LEVEL);
                double[] rgb = new double[3];
                for (int i=0; i<4; i++) {
                    double dark = black == null ? caps.get(SENSOR_BLACK_LEVEL_PATTERN).getOffsetForIndex(i%2,i/2) : black[i];
                    int c = "RGB".indexOf(pattern.charAt(i));
                    rgb[c] += (avg[i]-dark)/((limit == null ? white : limit)-dark)/(c==1 ? 2 : 1);
                }
                String line = String.format(Locale.ROOT, "%s %d %d %d %.8f %.8f %.8f %d\n",
                    token, timestamp, meta.get(CaptureResult.SENSOR_SENSITIVITY),
                    meta.get(CaptureResult.SENSOR_EXPOSURE_TIME), rgb[0], rgb[1], rgb[2], clipped);
                if (scan) {
                    Long skew = meta.get(CaptureResult.SENSOR_ROLLING_SHUTTER_SKEW);
                    StringBuilder extra = new StringBuilder(line.trim());
                    extra.append(' ').append(skew == null ? 0L : skew);
                    extra.append(' ').append(reader.getHeight());
                    for (int v : rows) extra.append(' ').append(v);
                    for (int v : columns) extra.append(' ').append(v);
                    line = extra.append('\n').toString();
                }
                File tmp = new File(getFilesDir(), "sample");
                try (FileWriter out = new FileWriter(tmp)) { out.write(line); }
                if (!tmp.renameTo(reply)) throw new IOException("Scrittura campione fallita");
                status.setText(String.format(Locale.ROOT, "Campione %d\n\nR  %.1f%%     G  %.1f%%     B  %.1f%%\n\nTieni fermo il telefono",
                    ++count, rgb[0]*100, rgb[1]*100, rgb[2]*100));
                token = null;
                avg = null;
                meta = null;
                idle();
            } catch (Exception e) { fail(e.toString()); }
        }
    }
}
