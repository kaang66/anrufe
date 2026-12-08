// hoeren — Mac-Mikro -> SpeechTranscriber (macOS 26, on-device, deutsch)
//
// Gibt JSON-Zeilen auf stdout aus:
//   {"t":"bereit","geraet":"..."}            Mikro laeuft
//   {"t":"pegel","db":-38.1}                 alle 0,5 s, Lautstaerke
//   {"t":"zwischen","text":"..."}            laufender Text (fertige + vorlaeufige Teile)
//   {"t":"final","text":"...","dauer":12.3,"grund":"stille|stopp|max"}
//   {"t":"fehler","text":"..."}
//
// Stoppt bei: stdin-Ende, SIGINT/SIGTERM, --stille Sekunden Ruhe nach Sprache, --max Sekunden.
//
// Bauen:  swiftc -O hoeren.swift -o hoeren
// Nutzen: ./hoeren [--stille 4] [--max 120] [--geraet "Name"] [--liste]
//
// Das Audio verlaesst den Mac nie. Kein Netzwerk im Transkriptionspfad.

import Foundation
import AVFoundation
import Speech
import CoreAudio

// ---------- Ausgabe ----------
let ausgabeSperre = NSLock()
func zeile(_ obj: [String: Any]) {
    ausgabeSperre.lock(); defer { ausgabeSperre.unlock() }
    if let d = try? JSONSerialization.data(withJSONObject: obj, options: [.withoutEscapingSlashes]),
       let s = String(data: d, encoding: .utf8) {
        FileHandle.standardOutput.write((s + "\n").data(using: .utf8)!)
    }
}
func fehler(_ s: String) -> Never {
    zeile(["t": "fehler", "text": s])
    exit(1)
}

// ---------- Argumente ----------
var stilleSek: Double = 4
var maxSek: Double = 120
var geraetName: String? = nil
var nurListe = false
var args = Array(CommandLine.arguments.dropFirst())
while !args.isEmpty {
    let a = args.removeFirst()
    switch a {
    case "--stille": stilleSek = Double(args.isEmpty ? "" : args.removeFirst()) ?? 4
    case "--max": maxSek = Double(args.isEmpty ? "" : args.removeFirst()) ?? 120
    case "--geraet": geraetName = args.isEmpty ? nil : args.removeFirst()
    case "--liste": nurListe = true
    default: break
    }
}

// ---------- CoreAudio: Eingabegeraete ----------
func eingabeGeraete() -> [(id: AudioDeviceID, name: String)] {
    var addr = AudioObjectPropertyAddress(mSelector: kAudioHardwarePropertyDevices,
                                          mScope: kAudioObjectPropertyScopeGlobal,
                                          mElement: kAudioObjectPropertyElementMain)
    var size: UInt32 = 0
    guard AudioObjectGetPropertyDataSize(AudioObjectID(kAudioObjectSystemObject), &addr, 0, nil, &size) == noErr else { return [] }
    let n = Int(size) / MemoryLayout<AudioDeviceID>.size
    var ids = [AudioDeviceID](repeating: 0, count: n)
    guard AudioObjectGetPropertyData(AudioObjectID(kAudioObjectSystemObject), &addr, 0, nil, &size, &ids) == noErr else { return [] }
    var out: [(AudioDeviceID, String)] = []
    for id in ids {
        var a2 = AudioObjectPropertyAddress(mSelector: kAudioDevicePropertyStreamConfiguration,
                                            mScope: kAudioObjectPropertyScopeInput,
                                            mElement: kAudioObjectPropertyElementMain)
        var s2: UInt32 = 0
        guard AudioObjectGetPropertyDataSize(id, &a2, 0, nil, &s2) == noErr, s2 > 0 else { continue }
        let raw = UnsafeMutableRawPointer.allocate(byteCount: Int(s2), alignment: MemoryLayout<AudioBufferList>.alignment)
        defer { raw.deallocate() }
        let abl = raw.bindMemory(to: AudioBufferList.self, capacity: 1)
        guard AudioObjectGetPropertyData(id, &a2, 0, nil, &s2, abl) == noErr else { continue }
        let kanaele = UnsafeMutableAudioBufferListPointer(abl).reduce(0) { $0 + Int($1.mNumberChannels) }
        if kanaele == 0 { continue }
        var a3 = AudioObjectPropertyAddress(mSelector: kAudioObjectPropertyName,
                                            mScope: kAudioObjectPropertyScopeGlobal,
                                            mElement: kAudioObjectPropertyElementMain)
        var name: Unmanaged<CFString>? = nil
        var s3 = UInt32(MemoryLayout<Unmanaged<CFString>?>.size)
        let st = withUnsafeMutablePointer(to: &name) { p in
            AudioObjectGetPropertyData(id, &a3, 0, nil, &s3, p)
        }
        let n = (st == noErr && name != nil) ? (name!.takeRetainedValue() as String) : "Geraet \(id)"
        out.append((id, n))
    }
    return out
}

func standardEingabe() -> AudioDeviceID? {
    var addr = AudioObjectPropertyAddress(mSelector: kAudioHardwarePropertyDefaultInputDevice,
                                          mScope: kAudioObjectPropertyScopeGlobal,
                                          mElement: kAudioObjectPropertyElementMain)
    var id: AudioDeviceID = 0
    var size = UInt32(MemoryLayout<AudioDeviceID>.size)
    guard AudioObjectGetPropertyData(AudioObjectID(kAudioObjectSystemObject), &addr, 0, nil, &size, &id) == noErr else { return nil }
    return id
}

if nurListe {
    let std = standardEingabe()
    for g in eingabeGeraete() {
        zeile(["t": "geraet", "name": g.name, "id": Int(g.id), "standard": g.id == std])
    }
    exit(0)
}

// ---------- Stopp-Signale ----------
final class Stopp: @unchecked Sendable {
    private let l = NSLock()
    private var _grund: String? = nil
    var grund: String? { l.lock(); defer { l.unlock() }; return _grund }
    func setze(_ g: String) { l.lock(); if _grund == nil { _grund = g }; l.unlock() }
}
let stopp = Stopp()

signal(SIGINT) { _ in stopp.setze("stopp") }
signal(SIGTERM) { _ in stopp.setze("stopp") }
// stdin-Ende = Stopp (der Server schliesst die Pipe)
DispatchQueue.global().async {
    while let _ = readLine() {}
    stopp.setze("stopp")
}

// ---------- Pegel / Stille ----------
final class Pegel: @unchecked Sendable {
    private let l = NSLock()
    var letzteSprache: Date? = nil
    var letzterPegelDb: Double = -100
    var hatteSprache = false
    let schwelleDb: Double = -45
    func melde(_ db: Double, _ jetzt: Date) {
        l.lock(); defer { l.unlock() }
        letzterPegelDb = db
        if db > schwelleDb { letzteSprache = jetzt; hatteSprache = true }
    }
    func stilleSeit(_ jetzt: Date) -> Double? {
        l.lock(); defer { l.unlock() }
        guard hatteSprache, let s = letzteSprache else { return nil }
        return jetzt.timeIntervalSince(s)
    }
    func db() -> Double { l.lock(); defer { l.unlock() }; return letzterPegelDb }
}
let pegel = Pegel()

// ---------- Hauptteil ----------
@available(macOS 26.0, *)
func lauf() async {
    let locale = Locale(identifier: "de_DE")
    let transcriber = SpeechTranscriber(locale: locale,
                                        transcriptionOptions: [],
                                        reportingOptions: [.volatileResults],
                                        attributeOptions: [])
    let analyzer = SpeechAnalyzer(modules: [transcriber])
    guard let fmt = await SpeechAnalyzer.bestAvailableAudioFormat(compatibleWith: [transcriber]) else {
        fehler("Kein Audioformat fuer SpeechTranscriber (Sprachpaket de_DE installiert?)")
    }

    // Mikrofon-Freigabe sauber anfragen, statt beim Zugriff auf den Eingang zu haengen
    switch AVCaptureDevice.authorizationStatus(for: .audio) {
    case .authorized: break
    case .notDetermined:
        zeile(["t": "hinweis", "text": "Mikrofon-Freigabe: bitte im macOS-Dialog erlauben"])
        let ok = await withCheckedContinuation { (c: CheckedContinuation<Bool, Never>) in
            AVCaptureDevice.requestAccess(for: .audio) { c.resume(returning: $0) }
        }
        if !ok { fehler("Mikrofon verweigert. Systemeinstellungen > Datenschutz & Sicherheit > Mikrofon: Terminal erlauben.") }
    default:
        fehler("Mikrofon verweigert. Systemeinstellungen > Datenschutz & Sicherheit > Mikrofon: Terminal erlauben.")
    }

    let engine = AVAudioEngine()
    let input = engine.inputNode

    // Geraet waehlen (optional)
    var geraetText = "Standard-Eingang"
    if let wunsch = geraetName {
        let alle = eingabeGeraete()
        if let g = alle.first(where: { $0.name.localizedCaseInsensitiveContains(wunsch) }) {
            var id = g.id
            if let au = input.audioUnit {
                let st = AudioUnitSetProperty(au, kAudioOutputUnitProperty_CurrentDevice,
                                              kAudioUnitScope_Global, 0, &id,
                                              UInt32(MemoryLayout<AudioDeviceID>.size))
                if st != noErr { fehler("Geraet \(g.name) laesst sich nicht setzen (\(st))") }
                geraetText = g.name
            }
        } else {
            fehler("Kein Eingabegeraet passt zu '\(wunsch)'. Verfuegbar: " + alle.map { $0.name }.joined(separator: ", "))
        }
    } else if let std = standardEingabe(), let g = eingabeGeraete().first(where: { $0.id == std }) {
        geraetText = g.name
    }

    let inFmt = input.outputFormat(forBus: 0)
    guard inFmt.sampleRate > 0, inFmt.channelCount > 0 else {
        fehler("Kein Mikrofon-Eingang gefunden (Mikrofonzugriff fuer Terminal erlaubt?)")
    }
    guard let converter = AVAudioConverter(from: inFmt, to: fmt) else {
        fehler("Audio-Konverter fehlgeschlagen")
    }

    let (stream, cont) = AsyncStream<AnalyzerInput>.makeStream()

    input.installTap(onBus: 0, bufferSize: 4096, format: inFmt) { buf, _ in
        // Pegel
        if let ch = buf.floatChannelData, buf.frameLength > 0 {
            var sum: Float = 0
            let n = Int(buf.frameLength)
            for i in 0..<n { let v = ch[0][i]; sum += v * v }
            let rms = sqrt(sum / Float(n))
            let db = Double(20 * log10(max(rms, 1e-7)))
            pegel.melde(db, Date())
        }
        // Konvertieren
        let ratio = fmt.sampleRate / inFmt.sampleRate
        let cap = AVAudioFrameCount(Double(buf.frameLength) * ratio) + 32
        guard let out = AVAudioPCMBuffer(pcmFormat: fmt, frameCapacity: cap) else { return }
        var err: NSError? = nil
        var verbraucht = false
        let st = converter.convert(to: out, error: &err) { _, status in
            if verbraucht { status.pointee = .noDataNow; return nil }
            verbraucht = true
            status.pointee = .haveData
            return buf
        }
        if st != .error, out.frameLength > 0 {
            cont.yield(AnalyzerInput(buffer: out))
        }
    }

    do {
        engine.prepare()
        try engine.start()
    } catch {
        fehler("Mikrofon startet nicht: \(error.localizedDescription)")
    }

    let start = Date()
    zeile(["t": "bereit", "geraet": geraetText, "format": "\(Int(fmt.sampleRate)) Hz"])

    // Ergebnisse sammeln
    let sammler = Task<String, Never> {
        var fertig: [String] = []
        var laufend = ""
        do {
            for try await r in transcriber.results {
                let text = String(r.text.characters).trimmingCharacters(in: .whitespacesAndNewlines)
                if r.isFinal {
                    if !text.isEmpty { fertig.append(text) }
                    laufend = ""
                } else {
                    laufend = text
                }
                let ganz = (fertig + (laufend.isEmpty ? [] : [laufend])).joined(separator: " ")
                zeile(["t": "zwischen", "text": ganz])
            }
        } catch {
            zeile(["t": "fehler", "text": "Transkription: \(error.localizedDescription)"])
        }
        return (fertig + (laufend.isEmpty ? [] : [laufend])).joined(separator: " ")
    }

    do {
        try await analyzer.start(inputSequence: stream)
    } catch {
        fehler("SpeechAnalyzer startet nicht: \(error.localizedDescription)")
    }

    // Wache: Stille, Maximum, Stoppsignal
    var letztePegelMeldung = Date()
    while stopp.grund == nil {
        try? await Task.sleep(nanoseconds: 100_000_000)
        let jetzt = Date()
        if jetzt.timeIntervalSince(letztePegelMeldung) >= 0.5 {
            letztePegelMeldung = jetzt
            zeile(["t": "pegel", "db": (pegel.db() * 10).rounded() / 10])
        }
        if maxSek > 0, jetzt.timeIntervalSince(start) >= maxSek { stopp.setze("max") }
        if stilleSek > 0, let s = pegel.stilleSeit(jetzt), s >= stilleSek { stopp.setze("stille") }
    }

    engine.stop()
    input.removeTap(onBus: 0)
    cont.finish()
    do {
        try await analyzer.finalizeAndFinishThroughEndOfInput()
    } catch {
        zeile(["t": "fehler", "text": "Abschluss: \(error.localizedDescription)"])
    }
    let text = await sammler.value
    let dauer = Date().timeIntervalSince(start)
    zeile(["t": "final", "text": text, "dauer": (dauer * 10).rounded() / 10, "grund": stopp.grund ?? "stopp"])
}

if #available(macOS 26.0, *) {
    let sem = DispatchSemaphore(value: 0)
    Task {
        await lauf()
        sem.signal()
    }
    sem.wait()
    exit(0)
} else {
    fehler("Braucht macOS 26")
}
