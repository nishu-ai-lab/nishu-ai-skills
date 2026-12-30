import CoreImage
import Foundation
import ImageIO
import UniformTypeIdentifiers
import Vision

struct CropError: LocalizedError {
    let message: String
    var errorDescription: String? { message }
}

func makeAnchor(from input: URL, context: CIContext) throws -> CGImage {
    guard let oriented = CIImage(contentsOf: input, options: [.applyOrientationProperty: true]),
          let image = context.createCGImage(oriented, from: oriented.extent) else {
        throw CropError(message: "无法解码图像")
    }

    let request = VNDetectFaceRectanglesRequest()
    try VNImageRequestHandler(cgImage: image, orientation: .up).perform([request])
    let faces = (request.results ?? []).map(\.boundingBox).sorted {
        $0.width * $0.height > $1.width * $1.height
    }
    guard let face = faces.first else {
        throw CropError(message: "未检测到清晰人脸")
    }
    if let other = faces.dropFirst().first, other.width * other.height >= face.width * face.height * 0.20 {
        throw CropError(message: "检测到多个显著人脸，请换单人参考")
    }

    // Vision uses normalized coordinates measured from the bottom left.
    // CGImage cropping uses pixel coordinates measured from the top left.
    let width = CGFloat(image.width)
    let height = CGFloat(image.height)
    let faceRect = CGRect(
        x: face.minX * width,
        y: (1 - face.maxY) * height,
        width: face.width * width,
        height: face.height * height
    ).integral
    guard min(faceRect.width, faceRect.height) >= 96 else {
        throw CropError(message: "人脸在原图中的有效尺寸不足 96 像素")
    }

    let preferredEdge = max(256, ceil(max(faceRect.width, faceRect.height) * 2.15))
    let edge = min(preferredEdge, width, height)
    guard edge >= 256 else {
        throw CropError(message: "原图无法裁出保留面部轮廓的 256 像素以上正方形")
    }

    // Favor headroom above the inner face box so the full crown and hairline stay intact.
    let left = min(max(round(faceRect.midX - edge / 2), 0), width - edge)
    let top = min(max(round(faceRect.midY - edge / 2 - faceRect.height * 0.16), 0), height - edge)
    let cropRect = CGRect(x: left, y: top, width: edge, height: edge)
    guard cropRect.contains(faceRect), let crop = image.cropping(to: cropRect) else {
        throw CropError(message: "正方形裁切会截断检测到的面部范围")
    }
    return crop
}

func saveJPEG(_ image: CGImage, to url: URL) throws {
    guard let destination = CGImageDestinationCreateWithURL(
        url as CFURL, UTType.jpeg.identifier as CFString, 1, nil
    ) else {
        throw CropError(message: "无法创建锚点文件")
    }
    let settings = [kCGImageDestinationLossyCompressionQuality: 0.96] as CFDictionary
    CGImageDestinationAddImage(destination, image, settings)
    guard CGImageDestinationFinalize(destination) else {
        throw CropError(message: "无法写入锚点 JPEG")
    }
}

func run(_ arguments: [String]) throws {
    guard (2...5).contains(arguments.count) else {
        throw CropError(message: "用法: swift crop_face_anchors.swift <输出目录> <原照1> [<原照2> <原照3> <原照4>]")
    }
    let fileManager = FileManager.default
    let output = URL(fileURLWithPath: arguments[0], isDirectory: true).standardizedFileURL
    let sources = arguments.dropFirst().map { URL(fileURLWithPath: $0).standardizedFileURL }
    guard Set(sources.map { $0.resolvingSymlinksInPath() }).count == sources.count else {
        throw CropError(message: "请提供互不重复的原照")
    }
    let destinations = sources.indices.map {
        output.appendingPathComponent(String(format: "anchor-%02d.jpg", $0 + 1))
    }
    guard destinations.allSatisfy({ !fileManager.fileExists(atPath: $0.path) }) else {
        throw CropError(message: "已有同名锚点，请指定新的输出目录")
    }

    let context = CIContext()
    let crops = try sources.map { source in
        do {
            return try makeAnchor(from: source, context: context)
        } catch {
            throw CropError(message: "\(source.lastPathComponent)：\(error.localizedDescription)")
        }
    }

    try fileManager.createDirectory(at: output, withIntermediateDirectories: true)
    let staging = output.appendingPathComponent(".anchors-\(UUID().uuidString)", isDirectory: true)
    try fileManager.createDirectory(at: staging, withIntermediateDirectories: false)
    defer { try? fileManager.removeItem(at: staging) }

    for (crop, destination) in zip(crops, destinations) {
        try saveJPEG(crop, to: staging.appendingPathComponent(destination.lastPathComponent))
    }
    var committed: [URL] = []
    do {
        for destination in destinations {
            let staged = staging.appendingPathComponent(destination.lastPathComponent)
            try fileManager.moveItem(at: staged, to: destination)
            committed.append(destination)
        }
    } catch {
        for destination in committed {
            try? fileManager.removeItem(at: destination)
        }
        throw error
    }
    for index in sources.indices {
        let crop = crops[index]
        print("\(destinations[index].path)\t\(crop.width)×\(crop.height)\t\(sources[index].path)")
    }
}

do {
    try run(Array(CommandLine.arguments.dropFirst()))
} catch {
    FileHandle.standardError.write(Data("\(error.localizedDescription)\n".utf8))
    exit(1)
}
