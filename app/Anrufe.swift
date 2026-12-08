// Anrufe.app: Mac-Fenster fuer das Anrufsystem.
// Startet den lokalen Server (server.py) mit, zeigt /schreibtisch in einem WebView,
// haelt die Mikrofon-Freigabe (fuer ./hoeren, das als Kindprozess laeuft) und zeigt
// den QR-Code fuers Handy. Bauen: ./bauen.sh  (swiftc, kein Xcode-Projekt noetig)

import SwiftUI
import WebKit
import AVFoundation
import CoreImage
import CoreImage.CIFilterBuiltins

// Repo-Ordner: schreibt bauen.sh beim Bauen als "AnrufeOrdner" in die Info.plist des Buendels
let ANRUFE_ORDNER = Bundle.main.object(forInfoDictionaryKey: "AnrufeOrdner") as? String ?? ""
let PORT: Int = {
    for f in ["einstellungen.json", "einstellungen.beispiel.json"] {
        if let d = FileManager.default.contents(atPath: ANRUFE_ORDNER + "/" + f),
           let j = try? JSONSerialization.jsonObject(with: d) as? [String: Any], let p = j["port"] as? Int {
            return p
        }
    }
    return 8791
}()
let BASIS = "http://127.0.0.1:\(PORT)"

// ------------------------------------------------------------------ Modell
final class Modell: ObservableObject {
    @Published var bereit = false
    @Published var fehler: String? = nil
    @Published var mikro = "wird gefragt"
    @Published var seite = "schreibtisch"   // schreibtisch | auswertung
    @Published var urlHandy = ""
    @Published var neuladen = 0
    private var server: Process? = nil
    private var eigener = false
    private var versuche = 0

    func start() {
        AVCaptureDevice.requestAccess(for: .audio) { ok in
            DispatchQueue.main.async { self.mikro = ok ? "erlaubt" : "verweigert" }
        }
        gesund { laeuft in
            if laeuft { self.fertig() } else { self.starteServer() }
        }
    }

    private func gesund(_ cb: @escaping (Bool) -> Void) {
        var req = URLRequest(url: URL(string: BASIS + "/gesund")!)
        req.timeoutInterval = 1.5
        URLSession.shared.dataTask(with: req) { d, r, _ in
            let ok = (r as? HTTPURLResponse)?.statusCode == 200 && d != nil
            DispatchQueue.main.async { cb(ok) }
        }.resume()
    }

    private func starteServer() {
        let fm = FileManager.default
        guard fm.fileExists(atPath: ANRUFE_ORDNER + "/server.py") else {
            fehler = "Ordner nicht gefunden:\n\(ANRUFE_ORDNER)\nNach dem Verschieben des Ordners app/bauen.sh neu ausfuehren."
            return
        }
        let py = fm.fileExists(atPath: "/opt/homebrew/bin/python3") ? "/opt/homebrew/bin/python3" : "/usr/bin/python3"
        let p = Process()
        p.executableURL = URL(fileURLWithPath: py)
        p.arguments = [ANRUFE_ORDNER + "/server.py", "--port", "\(PORT)"]
        p.currentDirectoryURL = URL(fileURLWithPath: ANRUFE_ORDNER)
        var env = ProcessInfo.processInfo.environment
        env["PATH"] = "/opt/homebrew/bin:/usr/local/bin:" + NSString(string: "~/.local/bin").expandingTildeInPath + ":/usr/bin:/bin:/usr/sbin:/sbin"
        env["PYTHONUNBUFFERED"] = "1"
        p.environment = env
        try? fm.createDirectory(atPath: ANRUFE_ORDNER + "/daten", withIntermediateDirectories: true)
        let log = ANRUFE_ORDNER + "/daten/anrufe-app.log"
        if !fm.fileExists(atPath: log) { fm.createFile(atPath: log, contents: nil) }
        if let h = FileHandle(forWritingAtPath: log) {
            h.seekToEndOfFile()
            p.standardOutput = h
            p.standardError = h
        }
        do {
            try p.run()
        } catch {
            fehler = "Server startet nicht: \(error.localizedDescription)"
            return
        }
        server = p
        eigener = true
        warte()
    }

    private func warte() {
        versuche += 1
        gesund { ok in
            if ok { self.fertig(); return }
            if let s = self.server, !s.isRunning {
                self.fehler = "Server ist sofort beendet. Siehe daten/anrufe-app.log"
                return
            }
            if self.versuche > 240 { self.fehler = "Server antwortet nicht auf Port \(PORT).\nFalls macOS nach Zugriff auf den Ordner oder das Mikrofon gefragt hat: erlauben und Anrufe neu starten."; return }
            DispatchQueue.main.asyncAfter(deadline: .now() + 0.5) { self.warte() }
        }
    }

    private func fertig() {
        bereit = true
        var req = URLRequest(url: URL(string: BASIS + "/api/zustand")!)
        req.timeoutInterval = 3
        URLSession.shared.dataTask(with: req) { d, _, _ in
            guard let d = d, let j = try? JSONSerialization.jsonObject(with: d) as? [String: Any],
                  let u = j["url_handy"] as? String else { return }
            DispatchQueue.main.async { self.urlHandy = u }
        }.resume()
    }

    func stop() {
        if eigener, let s = server, s.isRunning { s.terminate() }
    }

    func qr(_ text: String, groesse: CGFloat = 220) -> NSImage? {
        let f = CIFilter.qrCodeGenerator()
        f.message = Data(text.utf8)
        f.correctionLevel = "M"
        guard let img = f.outputImage else { return nil }
        let s = groesse / img.extent.width
        let out = img.transformed(by: CGAffineTransform(scaleX: s, y: s))
        let rep = NSCIImageRep(ciImage: out)
        let n = NSImage(size: rep.size)
        n.addRepresentation(rep)
        return n
    }
}

// ------------------------------------------------------------------ WebView
struct Web: NSViewRepresentable {
    @EnvironmentObject var m: Modell
    func makeCoordinator() -> Koord { Koord() }
    func makeNSView(context: Context) -> WKWebView {
        let cfg = WKWebViewConfiguration()
        cfg.preferences.setValue(true, forKey: "developerExtrasEnabled")
        let w = WKWebView(frame: .zero, configuration: cfg)
        w.navigationDelegate = context.coordinator
        w.setValue(false, forKey: "drawsBackground")
        w.load(URLRequest(url: URL(string: BASIS + "/" + m.seite)!))
        context.coordinator.seite = m.seite
        context.coordinator.neuladen = m.neuladen
        return w
    }
    func updateNSView(_ w: WKWebView, context: Context) {
        if context.coordinator.seite != m.seite {
            context.coordinator.seite = m.seite
            w.load(URLRequest(url: URL(string: BASIS + "/" + m.seite)!))
        } else if context.coordinator.neuladen != m.neuladen {
            context.coordinator.neuladen = m.neuladen
            w.reload()
        }
    }
    final class Koord: NSObject, WKNavigationDelegate {
        var seite = ""
        var neuladen = 0
        func webView(_ w: WKWebView, decidePolicyFor a: WKNavigationAction, decisionHandler: @escaping (WKNavigationActionPolicy) -> Void) {
            if let u = a.request.url, let h = u.host, h != "127.0.0.1", h != "localhost" {
                NSWorkspace.shared.open(u)   // fremde Links (Website des Betriebs) im Browser
                decisionHandler(.cancel)
                return
            }
            decisionHandler(.allow)
        }
    }
}

// ------------------------------------------------------------------ Ansichten
struct Inhalt: View {
    @EnvironmentObject var m: Modell
    @State private var zeigeQR = false

    var body: some View {
        ZStack {
            Color(red: 0.969, green: 0.957, blue: 0.925).ignoresSafeArea()
            if let f = m.fehler {
                VStack(spacing: 12) {
                    Image(systemName: "exclamationmark.triangle.fill").font(.system(size: 40)).foregroundStyle(.yellow)
                    Text("Anrufe kann nicht starten").font(.title2.bold())
                    Text(f).multilineTextAlignment(.center).foregroundStyle(.secondary)
                }.padding(40)
            } else if m.bereit {
                Web().ignoresSafeArea()
            } else {
                VStack(spacing: 14) {
                    ProgressView().controlSize(.large)
                    Text("Server startet …").foregroundStyle(.secondary)
                    Text("Fragt macOS nach Zugriff auf den Ordner oder das Mikrofon: erlauben. Das kommt nur beim ersten Mal.").font(.caption).foregroundStyle(.tertiary).multilineTextAlignment(.center).frame(maxWidth: 360)
                }
            }
        }
        .toolbar {
            ToolbarItemGroup(placement: .navigation) {
                Picker("", selection: $m.seite) {
                    Text("Schreibtisch").tag("schreibtisch")
                    Text("Auswertung").tag("auswertung")
                }.pickerStyle(.segmented).frame(width: 220)
            }
            ToolbarItemGroup(placement: .primaryAction) {
                HStack(spacing: 6) {
                    Circle().fill(m.bereit ? Color.green : Color.gray).frame(width: 8, height: 8)
                    Text(m.bereit ? "Server läuft" : "startet").font(.caption).foregroundStyle(.secondary)
                    Circle().fill(m.mikro == "erlaubt" ? Color.green : (m.mikro == "verweigert" ? Color.red : Color.gray)).frame(width: 8, height: 8).padding(.leading, 8)
                    Text("Mikro " + m.mikro).font(.caption).foregroundStyle(.secondary)
                }
                Button { m.neuladen += 1 } label: { Label("Neu laden", systemImage: "arrow.clockwise") }
                Button { zeigeQR.toggle() } label: { Label("Handy", systemImage: "iphone") }
                    .popover(isPresented: $zeigeQR, arrowEdge: .bottom) {
                        VStack(spacing: 10) {
                            Text("Auf dem iPhone öffnen").font(.headline)
                            if !m.urlHandy.isEmpty, let img = m.qr(m.urlHandy) {
                                Image(nsImage: img).interpolation(.none).resizable().frame(width: 220, height: 220)
                                    .background(Color.white).cornerRadius(8)
                            }
                            Text(m.urlHandy.isEmpty ? "Adresse wird geladen …" : m.urlHandy).font(.system(.body, design: .monospaced)).textSelection(.enabled)
                            Text("Gleiches WLAN. In Safari öffnen, dann „Zum Home-Bildschirm“.").font(.caption).foregroundStyle(.secondary).multilineTextAlignment(.center)
                            Button("Adresse kopieren") {
                                NSPasteboard.general.clearContents()
                                NSPasteboard.general.setString(m.urlHandy, forType: .string)
                            }
                        }.padding(18).frame(width: 300)
                    }
            }
        }
        .navigationTitle("Anrufe")
        .frame(minWidth: 900, minHeight: 600)
        .onAppear { m.start() }
    }
}

final class AppDelegate: NSObject, NSApplicationDelegate {
    var m: Modell? = nil
    func applicationShouldTerminateAfterLastWindowClosed(_ sender: NSApplication) -> Bool { true }
    func applicationWillTerminate(_ notification: Notification) { m?.stop() }
}

@main
struct AnrufeApp: App {
    @NSApplicationDelegateAdaptor(AppDelegate.self) var delegate
    @StateObject private var m = Modell()
    var body: some Scene {
        WindowGroup("Anrufe") {
            Inhalt().environmentObject(m).onAppear { delegate.m = m }
        }
        .windowToolbarStyle(.unified)
        .defaultSize(width: 1320, height: 900)
        .commands { CommandGroup(replacing: .newItem) { } }
    }
}
