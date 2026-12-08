// hoeren — Mac mic -> SpeechTranscriber (macOS 26, on-device)
//
// Writes JSON lines to stdout:
//   {"t":"bereit","geraet":"..."}            mic is running
//   {"t":"pegel","db":-38.1}                 every 0.5 s, input level
//   {"t":"zwischen","text":"..."}            running text (final + tentative parts)
//   {"t":"final","text":"...","dauer":12.3,"grund":"stille|stopp|max"}
//   {"t":"fehler","text":"..."}
//
// Stops on: end of stdin, SIGINT/SIGTERM, --stille seconds of silence after speech, --max seconds.
//
// Build:  swiftc -O hoeren.swift -o hoeren
// Use:    ./hoeren [--stille 4] [--max 120] [--sprache en-US] [--geraet "Name"] [--liste]
//         --sprache is a BCP-47 tag (en-US, de-DE, es-ES ...); the server passes "sprache" from einstellungen.json.
//
// The audio never leaves the Mac. No network in the transcription path.

import Foundation
import AVFoundation
import Speech
import CoreAudio

// ---------- Output ----------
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

// ---------- Arguments ----------
var stilleSek: Double = 4
var maxSek: Double = 120
var geraetName: String? = nil
var sprache = "en-US"
var nurListe = false
var args = Array(CommandLine.arguments.dropFirst())
while !args.isEmpty {
    let a = args.removeFirst()
    switch a {
    case "--stille": stilleSek = Double(args.isEmpty ? "" : args.removeFirst()) ?? 4
    case "--max": maxSek = Double(args.isEmpty ? "" : args.removeFirst()) ?? 120
    case "--geraet": geraetName = args.isEmpty ? nil : args.removeFirst()
    case "--sprache": sprache = args.isEmpty ? "en-US" : args.removeFirst()
    case "--liste": nurListe = true
    default: break
    }
}

// ---------- CoreAudio: input devices ----------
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
        let n = (st == noErr && name != nil) ? (name!.takeRetainedValue() as String) : "Device \(id)"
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

// ---------- Stop signals ----------
final class Stopp: @unchecked Sendable {
    private let l = NSLock()
    private var _grund: String? = nil
    var grund: String? { l.lock(); defer { l.unlock() }; return _grund }
    func setze(_ g: String) { l.lock(); if _grund == nil { _grund = g }; l.unlock() }
}
let stopp = Stopp()

signal(SIGINT) { _ in stopp.setze("stopp") }
signal(SIGTERM) { _ in stopp.setze("stopp") }
// end of stdin = stop (the server closes the pipe)
DispatchQueue.global().async {
    while let _ = readLine() {}
    stopp.setze("stopp")
}

// ---------- Level / silence ----------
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

// ---------- Main ----------
@available(macOS 26.0, *)
func lauf() async {
    let locale = Locale(identifier: sprache.isEmpty ? "en_US" : sprache.replacingOccurrences(of: "-", with: "_"))
    let transcriber = SpeechTranscriber(locale: locale,
                                        transcriptionOptions: [],
                                        reportingOptions: [.volatileResults],
                                        attributeOptions: [])
    let analyzer = SpeechAnalyzer(modules: [transcriber])
    guard let fmt = await SpeechAnalyzer.bestAvailableAudioFormat(compatibleWith: [transcriber]) else {
        fehler("No audio format for SpeechTranscriber. Is the speech pack for \(locale.identifier) installed?")
    }

    // ask for mic access properly instead of hanging on the input
    switch AVCaptureDevice.authorizationStatus(for: .audio) {
    case .authorized: break
    case .notDetermined:
        zeile(["t": "hinweis", "text": "Microphone access: please allow it in the macOS dialog"])
        let ok = await withCheckedContinuation { (c: CheckedContinuation<Bool, Never>) in
            AVCaptureDevice.requestAccess(for: .audio) { c.resume(returning: $0) }
        }
        if !ok { fehler("Microphone denied. System Settings > Privacy & Security > Microphone: allow Terminal.") }
    default:
        fehler("Microphone denied. System Settings > Privacy & Security > Microphone: allow Terminal.")
    }

    let engine = AVAudioEngine()
    let input = engine.inputNode

    // pick a device (optional)
    var geraetText = "Default input"
    if let wunsch = geraetName {
        let alle = eingabeGeraete()
        if let g = alle.first(where: { $0.name.localizedCaseInsensitiveContains(wunsch) }) {
            var id = g.id
            if let au = input.audioUnit {
                let st = AudioUnitSetProperty(au, kAudioOutputUnitProperty_CurrentDevice,
                                              kAudioUnitScope_Global, 0, &id,
                                              UInt32(MemoryLayout<AudioDeviceID>.size))
                if st != noErr { fehler("Cannot select device \(g.name) (\(st))") }
                geraetText = g.name
            }
        } else {
            fehler("No input device matches '\(wunsch)'. Available: " + alle.map { $0.name }.joined(separator: ", "))
        }
    } else if let std = standardEingabe(), let g = eingabeGeraete().first(where: { $0.id == std }) {
        geraetText = g.name
    }

    let inFmt = input.outputFormat(forBus: 0)
    guard inFmt.sampleRate > 0, inFmt.channelCount > 0 else {
        fehler("No microphone input found (is microphone access allowed for Terminal?)")
    }
    guard let converter = AVAudioConverter(from: inFmt, to: fmt) else {
        fehler("Audio converter failed")
    }

    let (stream, cont) = AsyncStream<AnalyzerInput>.makeStream()

    input.installTap(onBus: 0, bufferSize: 4096, format: inFmt) { buf, _ in
        // level
        if let ch = buf.floatChannelData, buf.frameLength > 0 {
            var sum: Float = 0
            let n = Int(buf.frameLength)
            for i in 0..<n { let v = ch[0][i]; sum += v * v }
            let rms = sqrt(sum / Float(n))
            let db = Double(20 * log10(max(rms, 1e-7)))
            pegel.melde(db, Date())
        }
        // convert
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
        fehler("Microphone does not start: \(error.localizedDescription)")
    }

    let start = Date()
    zeile(["t": "bereit", "geraet": geraetText, "format": "\(Int(fmt.sampleRate)) Hz"])

    // collect results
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
            zeile(["t": "fehler", "text": "Transcription (\(locale.identifier)): \(error.localizedDescription)"])
        }
        return (fertig + (laufend.isEmpty ? [] : [laufend])).joined(separator: " ")
    }

    do {
        try await analyzer.start(inputSequence: stream)
    } catch {
        fehler("SpeechAnalyzer does not start (speech pack for \(locale.identifier) installed?): \(error.localizedDescription)")
    }

    // watch: silence, maximum, stop signal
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
        zeile(["t": "fehler", "text": "Finishing: \(error.localizedDescription)"])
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
    fehler("Needs macOS 26")
}
