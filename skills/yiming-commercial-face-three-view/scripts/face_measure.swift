// 人脸测量：输出每张图（或三联图每一格）的人脸尺寸、转头角度、五点关键点与正脸比例。
// 用法: swift face_measure.swift [--split 3] <图1> [<图2> ...]   → 每行一个 JSON
import CoreImage
import Foundation
import Vision

func load(_ path: String) -> CGImage? {
    guard let ci = CIImage(contentsOf: URL(fileURLWithPath: path), options: [.applyOrientationProperty: true]) else { return nil }
    return CIContext().createCGImage(ci, from: ci.extent)
}

func measure(_ image: CGImage, label: String) -> [String: Any] {
    let W = CGFloat(image.width), H = CGFloat(image.height)
    let req = VNDetectFaceLandmarksRequest()
    try? VNImageRequestHandler(cgImage: image, orientation: .up).perform([req])
    let faces = (req.results ?? []).sorted { $0.boundingBox.width * $0.boundingBox.height > $1.boundingBox.width * $1.boundingBox.height }
    guard let f = faces.first else { return ["image": label, "error": "no_face"] }
    let bb = f.boundingBox
    func px(_ p: CGPoint) -> CGPoint {
        CGPoint(x: (bb.minX + p.x * bb.width) * W, y: (1 - (bb.minY + p.y * bb.height)) * H)
    }
    func pts(_ r: VNFaceLandmarkRegion2D?) -> [CGPoint] { (r?.normalizedPoints ?? []).map(px) }
    func center(_ a: [CGPoint]) -> CGPoint? {
        a.isEmpty ? nil : CGPoint(x: a.map(\.x).reduce(0, +) / CGFloat(a.count), y: a.map(\.y).reduce(0, +) / CGFloat(a.count))
    }
    var out: [String: Any] = [
        "image": label, "width": image.width, "height": image.height,
        "faces": faces.count,
        "face_box_px": [Int(bb.width * W), Int(bb.height * H)],
        "yaw": f.yaw.map { $0.doubleValue * 180 / .pi } ?? -999,
        "roll": f.roll.map { $0.doubleValue * 180 / .pi } ?? -999,
        "pitch": f.pitch.map { $0.doubleValue * 180 / .pi } ?? -999,
    ]
    guard let lm = f.landmarks else { return out }
    let eyes = [center(pts(lm.leftPupil)) ?? center(pts(lm.leftEye)), center(pts(lm.rightPupil)) ?? center(pts(lm.rightEye))].compactMap { $0 }.sorted { $0.x < $1.x }
    let lips = pts(lm.outerLips)
    let nose = pts(lm.nose)
    let noseCrest = pts(lm.noseCrest)
    let contour = pts(lm.faceContour)
    guard eyes.count == 2, !lips.isEmpty, !nose.isEmpty, !contour.isEmpty else { return out }
    let mouthL = lips.min { $0.x < $1.x }!, mouthR = lips.max { $0.x < $1.x }!
    // 优先取鼻梁中脊线(noseCrest)最下端作为真正解剖鼻尖，避免侧脸时 lm.nose 误取鼻翼底点导致偏移反号
    let noseTip = noseCrest.max { $0.y < $1.y } ?? nose.max { $0.y < $1.y }!
    let chin = contour.max { $0.y < $1.y }!
    let contourMinX = contour.map(\.x).min()!
    let contourMaxX = contour.map(\.x).max()!
    let faceW = contourMaxX - contourMinX
    func d(_ a: CGPoint, _ b: CGPoint) -> Double { Double(hypot(a.x - b.x, a.y - b.y)) }
    let eyeMid = CGPoint(x: (eyes[0].x + eyes[1].x) / 2, y: (eyes[0].y + eyes[1].y) / 2)
    let mouthMid = CGPoint(x: (mouthL.x + mouthR.x) / 2, y: (mouthL.y + mouthR.y) / 2)
    let iod = d(eyes[0], eyes[1])
    out["five_points"] = [eyes[0], eyes[1], noseTip, mouthL, mouthR].map { [Double($0.x), Double($0.y)] }
    out["contour_x_range"] = [Double(contourMinX), Double(contourMaxX)]
    out["ratios"] = [
        "eye_dist/face_w": iod / Double(faceW),
        "mouth_w/eye_dist": d(mouthL, mouthR) / iod,
        "eye_to_nose/eye_to_mouth": d(eyeMid, noseTip) / d(eyeMid, mouthMid),
        "face_w/eye_to_chin": Double(faceW) / d(eyeMid, chin),
        "mouth_to_chin/eye_to_chin": d(mouthMid, chin) / d(eyeMid, chin),
    ]
    return out
}

var args = Array(CommandLine.arguments.dropFirst())
var split = 1
if args.first == "--split", args.count > 1 { split = Int(args[1]) ?? 1; args.removeFirst(2) }
for path in args {
    guard let img = load(path) else { print("{\"image\":\"\(path)\",\"error\":\"decode\"}"); continue }
    let pw = img.width / split
    for i in 0..<split {
        let cell = split == 1 ? img : img.cropping(to: CGRect(x: i * pw, y: 0, width: pw, height: img.height))!
        let label = split == 1 ? path : "\(path)#\(i + 1)"
        let data = try! JSONSerialization.data(withJSONObject: measure(cell, label: label), options: [.sortedKeys])
        print(String(data: data, encoding: .utf8)!)
    }
}
