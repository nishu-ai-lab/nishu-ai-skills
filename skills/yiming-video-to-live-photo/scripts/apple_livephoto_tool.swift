import Foundation
import ImageIO
import AVFoundation
import CoreMedia

func usage() -> Never {
    fputs("""
    Usage:
      apple_livephoto_tool write-jpg <input.jpg> <output.jpg> <asset-id>
      apple_livephoto_tool write-mov <input.mov> <output.mov> <asset-id> [--still-time-sec <sec>]
      apple_livephoto_tool verify <live.jpg> <live.mov>
    """, stderr)
    exit(2)
}

func writeJpg(inputPath: String, outputPath: String, assetIdentifier: String) {
    let inputURL = URL(fileURLWithPath: inputPath)
    let outputURL = URL(fileURLWithPath: outputPath)
    try? FileManager.default.removeItem(at: outputURL)

    guard let source = CGImageSourceCreateWithURL(inputURL as CFURL, nil) else {
        fputs("Error: could not open input image: \(inputPath)\n", stderr)
        exit(1)
    }
    guard let imageType = CGImageSourceGetType(source) else {
        fputs("Error: could not determine image type\n", stderr)
        exit(1)
    }
    let imageCount = CGImageSourceGetCount(source)
    guard let destination = CGImageDestinationCreateWithURL(outputURL as CFURL, imageType, imageCount, nil) else {
        fputs("Error: could not create output image: \(outputPath)\n", stderr)
        exit(1)
    }

    for index in 0..<imageCount {
        var properties = (CGImageSourceCopyPropertiesAtIndex(source, index, nil) as? [String: Any]) ?? [:]
        var makerApple = (properties[kCGImagePropertyMakerAppleDictionary as String] as? [String: Any]) ?? [:]
        makerApple["17"] = assetIdentifier
        properties[kCGImagePropertyMakerAppleDictionary as String] = makerApple
        CGImageDestinationAddImageFromSource(destination, source, index, properties as CFDictionary)
    }

    guard CGImageDestinationFinalize(destination) else {
        fputs("Error: could not finalize output image\n", stderr)
        exit(1)
    }
    print("Wrote Apple MakerNote asset identifier: \(assetIdentifier)")
}

func quickTimeMetadataItem(key: String, value: NSCopying & NSObjectProtocol, dataType: String) -> AVMutableMetadataItem {
    let item = AVMutableMetadataItem()
    item.keySpace = .quickTimeMetadata
    item.key = key as NSString
    item.value = value
    item.dataType = dataType
    return item
}

func writeMov(inputPath: String, outputPath: String, assetIdentifier: String, stillTimeSec: Double) {
    let inputURL = URL(fileURLWithPath: inputPath)
    let outputURL = URL(fileURLWithPath: outputPath)
    try? FileManager.default.removeItem(at: outputURL)

    let asset = AVURLAsset(url: inputURL)
    let semaphore = DispatchSemaphore(value: 0)
    var didFail = false

    Task {
        do {
            let videoTracks = try await asset.loadTracks(withMediaType: .video)
            guard let videoTrack = videoTracks.first else {
                throw NSError(domain: "LivePhotoMetadata", code: 1, userInfo: [NSLocalizedDescriptionKey: "No video track"])
            }
            let audioTracks = try await asset.loadTracks(withMediaType: .audio)
            let audioTrack = audioTracks.first

            let reader = try AVAssetReader(asset: asset)
            let videoReaderOutput = AVAssetReaderTrackOutput(track: videoTrack, outputSettings: nil)
            videoReaderOutput.alwaysCopiesSampleData = false
            guard reader.canAdd(videoReaderOutput) else {
                throw NSError(domain: "LivePhotoMetadata", code: 2, userInfo: [NSLocalizedDescriptionKey: "Cannot add video reader output"])
            }
            reader.add(videoReaderOutput)

            var audioReaderOutput: AVAssetReaderTrackOutput? = nil
            if let audioTrack {
                let aOut = AVAssetReaderTrackOutput(track: audioTrack, outputSettings: nil)
                aOut.alwaysCopiesSampleData = false
                if reader.canAdd(aOut) {
                    reader.add(aOut)
                    audioReaderOutput = aOut
                }
            }

            let writer = try AVAssetWriter(outputURL: outputURL, fileType: .mov)
            let videoFormats = try await videoTrack.load(.formatDescriptions)
            let videoWriterInput = AVAssetWriterInput(mediaType: .video, outputSettings: nil, sourceFormatHint: videoFormats.first)
            videoWriterInput.expectsMediaDataInRealTime = false
            videoWriterInput.transform = try await videoTrack.load(.preferredTransform)
            guard writer.canAdd(videoWriterInput) else {
                throw NSError(domain: "LivePhotoMetadata", code: 3, userInfo: [NSLocalizedDescriptionKey: "Cannot add video writer input"])
            }
            writer.add(videoWriterInput)

            var audioWriterInput: AVAssetWriterInput? = nil
            if let audioTrack, audioReaderOutput != nil {
                let audioFormats = try await audioTrack.load(.formatDescriptions)
                let aIn = AVAssetWriterInput(mediaType: .audio, outputSettings: nil, sourceFormatHint: audioFormats.first)
                aIn.expectsMediaDataInRealTime = false
                if writer.canAdd(aIn) {
                    writer.add(aIn)
                    audioWriterInput = aIn
                }
            }

            let contentIdentifier = quickTimeMetadataItem(
                key: "com.apple.quicktime.content.identifier",
                value: assetIdentifier as NSString,
                dataType: "com.apple.metadata.datatype.UTF-8"
            )
            writer.metadata = [contentIdentifier]

            let metadataSpec: [String: Any] = [
                kCMMetadataFormatDescriptionMetadataSpecificationKey_Identifier as String: "mdta/com.apple.quicktime.still-image-time",
                kCMMetadataFormatDescriptionMetadataSpecificationKey_DataType as String: "com.apple.metadata.datatype.int8"
            ]
            var metadataDescription: CMFormatDescription?
            let status = CMMetadataFormatDescriptionCreateWithMetadataSpecifications(
                allocator: kCFAllocatorDefault,
                metadataType: kCMMetadataFormatType_Boxed,
                metadataSpecifications: [metadataSpec] as CFArray,
                formatDescriptionOut: &metadataDescription
            )
            guard status == noErr, let metadataDescription else {
                throw NSError(domain: "LivePhotoMetadata", code: 4, userInfo: [NSLocalizedDescriptionKey: "Cannot create metadata description"])
            }

            let metadataInput = AVAssetWriterInput(mediaType: .metadata, outputSettings: nil, sourceFormatHint: metadataDescription)
            let metadataAdaptor = AVAssetWriterInputMetadataAdaptor(assetWriterInput: metadataInput)
            guard writer.canAdd(metadataInput) else {
                throw NSError(domain: "LivePhotoMetadata", code: 5, userInfo: [NSLocalizedDescriptionKey: "Cannot add metadata input"])
            }
            writer.add(metadataInput)

            guard writer.startWriting() else {
                throw writer.error ?? NSError(domain: "LivePhotoMetadata", code: 6)
            }
            guard reader.startReading() else {
                throw reader.error ?? NSError(domain: "LivePhotoMetadata", code: 7)
            }

            writer.startSession(atSourceTime: .zero)

            let startCM = CMTime(seconds: max(0.0, stillTimeSec), preferredTimescale: 600)
            let stillImageTime = quickTimeMetadataItem(
                key: "com.apple.quicktime.still-image-time",
                value: NSNumber(value: Int8(0)),
                dataType: "com.apple.metadata.datatype.int8"
            )
            let stillGroup = AVTimedMetadataGroup(
                items: [stillImageTime],
                timeRange: CMTimeRange(start: startCM, duration: CMTime(value: 1, timescale: 600))
            )
            guard metadataAdaptor.append(stillGroup) else {
                throw writer.error ?? NSError(domain: "LivePhotoMetadata", code: 8, userInfo: [NSLocalizedDescriptionKey: "Could not append still image time metadata"])
            }
            metadataInput.markAsFinished()

            let group = DispatchGroup()

            group.enter()
            let videoQueue = DispatchQueue(label: "livephoto.video.writer")
            videoWriterInput.requestMediaDataWhenReady(on: videoQueue) {
                while videoWriterInput.isReadyForMoreMediaData {
                    if let sample = videoReaderOutput.copyNextSampleBuffer() {
                        if !videoWriterInput.append(sample) {
                            didFail = true
                            reader.cancelReading()
                            videoWriterInput.markAsFinished()
                            group.leave()
                            return
                        }
                    } else {
                        videoWriterInput.markAsFinished()
                        group.leave()
                        return
                    }
                }
            }

            if let aOut = audioReaderOutput, let aIn = audioWriterInput {
                group.enter()
                let audioQueue = DispatchQueue(label: "livephoto.audio.writer")
                aIn.requestMediaDataWhenReady(on: audioQueue) {
                    while aIn.isReadyForMoreMediaData {
                        if let sample = aOut.copyNextSampleBuffer() {
                            if !aIn.append(sample) {
                                didFail = true
                                reader.cancelReading()
                                aIn.markAsFinished()
                                group.leave()
                                return
                            }
                        } else {
                            aIn.markAsFinished()
                            group.leave()
                            return
                        }
                    }
                }
            }

            group.notify(queue: DispatchQueue.global(qos: .userInitiated)) {
                if didFail {
                    writer.cancelWriting()
                    semaphore.signal()
                } else {
                    writer.finishWriting {
                        if writer.status != .completed {
                            didFail = true
                            fputs("Error: writer failed: \(writer.error?.localizedDescription ?? "unknown")\n", stderr)
                        }
                        semaphore.signal()
                    }
                }
            }
        } catch {
            didFail = true
            fputs("Error: \(error.localizedDescription)\n", stderr)
            semaphore.signal()
        }
    }

    semaphore.wait()
    if didFail { exit(1) }
    print("Wrote QuickTime Live Photo metadata: \(assetIdentifier)")
}

func verifyPair(jpgPath: String, movPath: String) {
    let jpgURL = URL(fileURLWithPath: jpgPath)
    let movURL = URL(fileURLWithPath: movPath)

    var jpgAssetId: String? = nil
    if let source = CGImageSourceCreateWithURL(jpgURL as CFURL, nil),
       let props = CGImageSourceCopyPropertiesAtIndex(source, 0, nil) as? [String: Any],
       let makerApple = props[kCGImagePropertyMakerAppleDictionary as String] as? [String: Any],
       let val = makerApple["17"] as? String {
        jpgAssetId = val
    }

    let asset = AVURLAsset(url: movURL)
    let semaphore = DispatchSemaphore(value: 0)
    var movAssetId: String? = nil
    var hasStillImageTrack = false
    var hasVideoTrack = false
    var hasAudioTrack = false

    Task {
        do {
            let metadata = try await asset.load(.metadata)
            for item in metadata {
                if item.keySpace == .quickTimeMetadata,
                   let key = item.key as? String,
                   key == "com.apple.quicktime.content.identifier",
                   let val = try await item.load(.stringValue) {
                    movAssetId = val
                }
            }
            let tracks = try await asset.load(.tracks)
            for track in tracks {
                if track.mediaType == .video { hasVideoTrack = true }
                if track.mediaType == .audio { hasAudioTrack = true }
                if track.mediaType == .metadata {
                    let descs = try await track.load(.formatDescriptions)
                    for desc in descs {
                        if let ids = CMMetadataFormatDescriptionGetIdentifiers(desc) as? [String],
                           ids.contains("mdta/com.apple.quicktime.still-image-time") {
                            hasStillImageTrack = true
                        }
                    }
                }
            }
        } catch {
            fputs("Error verifying MOV: \(error.localizedDescription)\n", stderr)
        }
        semaphore.signal()
    }
    semaphore.wait()

    let matched = (jpgAssetId != nil) && (jpgAssetId == movAssetId) && hasVideoTrack && hasStillImageTrack
    let payload: [String: Any] = [
        "valid": matched,
        "jpg_asset_id": jpgAssetId ?? "",
        "mov_asset_id": movAssetId ?? "",
        "ids_match": (jpgAssetId != nil && jpgAssetId == movAssetId),
        "has_video_track": hasVideoTrack,
        "has_audio_track": hasAudioTrack,
        "has_still_image_time_track": hasStillImageTrack
    ]
    if let data = try? JSONSerialization.data(withJSONObject: payload, options: [.sortedKeys]),
       let str = String(data: data, encoding: .utf8) {
        print(str)
    }
    if !matched { exit(1) }
}

let args = CommandLine.arguments
guard args.count >= 2 else { usage() }
switch args[1] {
case "write-jpg":
    guard args.count == 5 else { usage() }
    writeJpg(inputPath: args[2], outputPath: args[3], assetIdentifier: args[4])
case "write-mov":
    guard args.count == 5 || args.count == 7 else { usage() }
    var stillTime = 0.0
    if args.count == 7 {
        guard args[5] == "--still-time-sec", let sec = Double(args[6]) else { usage() }
        stillTime = sec
    }
    writeMov(inputPath: args[2], outputPath: args[3], assetIdentifier: args[4], stillTimeSec: stillTime)
case "verify":
    guard args.count == 4 else { usage() }
    verifyPair(jpgPath: args[2], movPath: args[3])
default:
    usage()
}
