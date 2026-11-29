import CoreGraphics
import Foundation
import ImageIO
import Vision

// Text recognition for MacShot.
//
// Reads one image and prints the recognised text to stdout, one line per
// observation, in reading order (top to bottom).  This uses Apple's Vision
// framework, the same engine behind Live Text, so there is no third-party
// dependency and no network access.
//
// Usage: MacShotOCR <image>

private func fail(_ message: String) -> Never {
    FileHandle.standardError.write(Data("MacShotOCR: \(message)\n".utf8))
    exit(1)
}

private func writeOut(_ text: String) {
    FileHandle.standardOutput.write(Data(text.utf8))
}

let arguments = CommandLine.arguments
guard arguments.count == 2 else {
    fail("usage: MacShotOCR <image>")
}

let url = URL(fileURLWithPath: arguments[1])
guard let source = CGImageSourceCreateWithURL(url as CFURL, nil),
      let image = CGImageSourceCreateImageAtIndex(source, 0, nil)
else {
    fail("cannot read image: \(url.path)")
}

let request = VNRecognizeTextRequest()
request.recognitionLevel = .accurate
request.usesLanguageCorrection = true
if #available(macOS 13.0, *) {
    request.automaticallyDetectsLanguage = true
}

let handler = VNImageRequestHandler(cgImage: image, options: [:])
do {
    try handler.perform([request])
} catch {
    fail("recognition failed: \(error.localizedDescription)")
}

let observations = request.results ?? []

// Vision usually returns reading order already, but sort by vertical then
// horizontal position so multi-line selections come out top-to-bottom.
let ordered = observations.sorted { left, right in
    let leftY = left.boundingBox.midY
    let rightY = right.boundingBox.midY
    if abs(leftY - rightY) > 0.01 {
        return leftY > rightY
    }
    return left.boundingBox.minX < right.boundingBox.minX
}

let lines: [String] = ordered.compactMap { observation in
    guard let candidate = observation.topCandidates(1).first else { return nil }
    let text = candidate.string.trimmingCharacters(in: .whitespaces)
    return text.isEmpty ? nil : text
}

writeOut(lines.joined(separator: "\n"))
