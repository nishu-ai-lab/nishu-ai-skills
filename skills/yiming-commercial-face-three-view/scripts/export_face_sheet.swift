import CoreImage
import Foundation
import ImageIO
import UniformTypeIdentifiers

struct ExportError: LocalizedError {
    let message: String
    var errorDescription: String? { message }
}

func run(_ arguments: [String]) throws {
    guard arguments.count == 2 else {
        throw ExportError(message: "用法: swift export_face_sheet.swift <候选图> <输出.jpg>")
    }
    let source = URL(fileURLWithPath: arguments[0])
    let output = URL(fileURLWithPath: arguments[1])
    guard ["jpg", "jpeg"].contains(output.pathExtension.lowercased()) else {
        throw ExportError(message: "输出路径须带 .jpg 或 .jpeg")
    }
    let fileManager = FileManager.default
    guard !fileManager.fileExists(atPath: output.path) else {
        throw ExportError(message: "输出文件已存在")
    }

    guard let oriented = CIImage(contentsOf: source, options: [.applyOrientationProperty: true]),
          let image = CIContext().createCGImage(oriented, from: oriented.extent) else {
        throw ExportError(message: "无法解码候选图")
    }

    // A 48×27 unit satisfies both the 16:9 canvas and equal integer panel widths.
    let units = min(image.width / 48, image.height / 27)
    let width = units * 48
    let height = units * 27
    guard width >= 960 else {
        throw ExportError(message: "候选图不足以导出宽度至少 960 像素的素模卡")
    }

    let sourceWidth = CGFloat(image.width)
    let sourceHeight = CGFloat(image.height)
    let scale = max(CGFloat(width) / sourceWidth, CGFloat(height) / sourceHeight)
    let drawnWidth = sourceWidth * scale
    let drawnHeight = sourceHeight * scale
    let horizontalTrim = max(0, 1 - CGFloat(width) / drawnWidth)
    let verticalTrim = max(0, 1 - CGFloat(height) / drawnHeight)
    guard horizontalTrim <= 0.02, verticalTrim <= 0.18 else {
        throw ExportError(message: "居中裁切会裁掉过多画面，请保留候选并复核")
    }

    guard let colorSpace = CGColorSpace(name: CGColorSpace.sRGB),
          let canvas = CGContext(
            data: nil, width: width, height: height, bitsPerComponent: 8,
            bytesPerRow: 0, space: colorSpace, bitmapInfo: CGImageAlphaInfo.noneSkipLast.rawValue
          ) else {
        throw ExportError(message: "无法创建导出画布")
    }
    canvas.setFillColor(gray: 1, alpha: 1)
    canvas.fill(CGRect(x: 0, y: 0, width: width, height: height))
    canvas.interpolationQuality = .high
    canvas.draw(image, in: CGRect(
        x: (CGFloat(width) - drawnWidth) / 2,
        y: (CGFloat(height) - drawnHeight) / 2,
        width: drawnWidth, height: drawnHeight
    ))
    guard let result = canvas.makeImage() else {
        throw ExportError(message: "无法生成导出图")
    }

    let bytes = NSMutableData()
    guard let destination = CGImageDestinationCreateWithData(
        bytes as CFMutableData, UTType.jpeg.identifier as CFString, 1, nil
    ) else {
        throw ExportError(message: "无法创建 JPEG 编码器")
    }
    let settings = [kCGImageDestinationLossyCompressionQuality: 0.96] as CFDictionary
    CGImageDestinationAddImage(destination, result, settings)
    guard CGImageDestinationFinalize(destination) else {
        throw ExportError(message: "无法编码导出图")
    }
    try (bytes as Data).write(to: output, options: .withoutOverwriting)
    print("\(output.path)\t\(width)×\(height)\t每格宽 \(width / 3) px")
}

do {
    try run(Array(CommandLine.arguments.dropFirst()))
} catch {
    FileHandle.standardError.write(Data("\(error.localizedDescription)\n".utf8))
    exit(1)
}
