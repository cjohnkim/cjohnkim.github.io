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
case "pcm":
    guard args.count == 5, let start = Double(args[3]), let end = Double(args[4]), end > start,
          let track = asset.tracks(withMediaType:.audio).first else { fail("Invalid source range") }
    let reader = try AVAssetReader(asset:asset)
    reader.timeRange = CMTimeRange(start:CMTime(seconds:start,preferredTimescale:48000),
                                   duration:CMTime(seconds:end-start,preferredTimescale:48000))
    let settings:[String:Any] = [AVFormatIDKey:kAudioFormatLinearPCM,AVSampleRateKey:24000,
                                 AVNumberOfChannelsKey:1,AVLinearPCMBitDepthKey:16,
                                 AVLinearPCMIsFloatKey:false,AVLinearPCMIsBigEndianKey:false,
                                 AVLinearPCMIsNonInterleaved:false]
    let output = AVAssetReaderTrackOutput(track:track,outputSettings:settings)
    reader.add(output)
    guard reader.startReading() else { fail(reader.error?.localizedDescription ?? "Could not open clip") }
    while let buffer = output.copyNextSampleBuffer() {
        guard let block = CMSampleBufferGetDataBuffer(buffer) else { fail("Missing audio buffer") }
        var data = Data(count:CMBlockBufferGetDataLength(block))
        let count = data.count
        let result = data.withUnsafeMutableBytes { ptr in
            CMBlockBufferCopyDataBytes(block, atOffset:0, dataLength:count, destination:ptr.baseAddress!)
        }
        guard result == kCMBlockBufferNoErr else { fail("Could not decode audio") }
        FileHandle.standardOutput.write(data)
    }
    guard reader.status == .completed else { fail(reader.error?.localizedDescription ?? "Incomplete clip") }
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
