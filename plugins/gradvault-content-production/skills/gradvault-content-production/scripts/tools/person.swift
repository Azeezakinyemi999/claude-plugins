// The presenter's face and outline in a still, found on this computer (macOS 14 or later).
//   person faces FILE...   one line of JSON for each picture: the face's place, how good it is, how open eyes and mouth are
//   person cut IN OUT      the person, with what they hold, on a clear background
// gvlib/visual.py compiles it once and does without it where that is not possible.
import CoreImage
import Foundation
import ImageIO
import UniformTypeIdentifiers
import Vision

func fail(_ why: String) -> Never { FileHandle.standardError.write((why + "\n").data(using: .utf8)!); exit(1) }

func picture(_ path: String) -> CGImage? {
    guard let s = CGImageSourceCreateWithURL(URL(fileURLWithPath: path) as CFURL, nil) else { return nil }
    return CGImageSourceCreateImageAtIndex(s, 0, nil)
}

/// Height against width: a closed eye is near 0.
func openness(_ part: VNFaceLandmarkRegion2D?, _ size: CGSize) -> Double {
    guard let p = part?.pointsInImage(imageSize: size), p.count > 3 else { return 0 }
    let xs = p.map { Double($0.x) }, ys = p.map { Double($0.y) }
    return (ys.max()! - ys.min()!) / max(1, xs.max()! - xs.min()!)
}

func face(_ path: String) -> [String: Any] {
    guard let im = picture(path) else { return ["file": path] }
    let size = CGSize(width: im.width, height: im.height), h = VNImageRequestHandler(cgImage: im, options: [:])
    let quality = VNDetectFaceCaptureQualityRequest(), marks = VNDetectFaceLandmarksRequest()
    try? h.perform([quality, marks])
    let wide = { (a: VNFaceObservation, b: VNFaceObservation) in a.boundingBox.width < b.boundingBox.width }
    guard let f = marks.results?.max(by: wide) else { return ["file": path] }
    let b = f.boundingBox, w = Double(size.width), t = Double(size.height), m = f.landmarks
    return ["file": path, "quality": Double(quality.results?.max(by: wide)?.faceCaptureQuality ?? 0),
            "eyes": (openness(m?.leftEye, size) + openness(m?.rightEye, size)) / 2, "mouth": openness(m?.innerLips, size),
            "x": Double(b.minX) * w, "y": (1 - Double(b.maxY)) * t, "w": Double(b.width) * w, "h": Double(b.height) * t]
}

let a = CommandLine.arguments
guard a.count > 2 else { fail("person faces FILE... | person cut IN OUT") }
switch a[1] {
case "faces":
    for path in a.dropFirst(2) {
        autoreleasepool {
            if let d = try? JSONSerialization.data(withJSONObject: face(path)), let s = String(data: d, encoding: .utf8) { print(s) }
        }
    }
case "cut":
    guard a.count == 4, let src = CIImage(contentsOf: URL(fileURLWithPath: a[2])) else { fail("cannot read the picture") }
    guard #available(macOS 14.0, *) else { fail("cutting a person out needs macOS 14 or later") }
    let h = VNImageRequestHandler(ciImage: src, options: [:]), r = VNGenerateForegroundInstanceMaskRequest()
    do {
        try h.perform([r])
        guard let o = r.results?.first else { fail("no person found") }
        let cut = try o.generateMaskedImage(ofInstances: o.allInstances, from: h, croppedToInstancesExtent: false)
        try CIContext().writePNGRepresentation(of: CIImage(cvPixelBuffer: cut), to: URL(fileURLWithPath: a[3]), format: .RGBA8,
                                               colorSpace: CGColorSpace(name: CGColorSpace.sRGB)!)
    } catch { fail("\(error)") }
default: fail("person faces FILE... | person cut IN OUT")
}
