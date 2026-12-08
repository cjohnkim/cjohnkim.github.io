import Foundation
import AVFoundation

let args = CommandLine.arguments
func fail(_ text: String) -> Never {
    FileHandle.standardError.write(Data((text + "\n").utf8))
    exit(1)
}
guard args.count >= 3 else { fail("Missing audio path") }
let url = URL(fileURLWithPath: args[2])
let asset = AVURLAsset(url: url)
switch args[1] {
case "metadata":
    let seconds = asset.duration.seconds
    guard seconds.isFinite, seconds > 0 else { fail("Could not read audio duration") }
    var tags = [String:String]()
    if let date = asset.creationDate?.dateValue {
        tags["creation_time"] = ISO8601DateFormatter().string(from: date)
    }
    for item in asset.commonMetadata where item.commonKey == .commonKeyTitle {
        tags["title"] = item.stringValue
    }
    let data = try JSONSerialization.data(withJSONObject: ["duration":seconds,"tags":tags])
    FileHandle.standardOutput.write(data)
case "play":
    let player = try AVAudioPlayer(contentsOf: url)
    player.currentTime = args.count > 3 ? Double(args[3]) ?? 0 : 0
    guard player.play() else { fail("Could not play audio") }
    while player.isPlaying { RunLoop.current.run(until: Date(timeIntervalSinceNow: 0.1)) }
case "convert":
    guard args.count == 4, let export = AVAssetExportSession(asset: asset, presetName: AVAssetExportPresetAppleM4A) else { fail("Could not convert recording") }
    export.outputURL = URL(fileURLWithPath: args[3])
    export.outputFileType = .m4a
    let done = DispatchSemaphore(value: 0)
    export.exportAsynchronously { done.signal() }
    done.wait()
    guard export.status == .completed else { fail(export.error?.localizedDescription ?? "Conversion failed") }
default: fail("Unknown audio operation")
}
