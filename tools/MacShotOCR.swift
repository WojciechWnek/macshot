import CoreGraphics
import Foundation
import ImageIO
import Vision

// Text recognition for MacShot.
//
// Reads one image and prints the recognised text to stdout, one line per visual
// row (top to bottom, then left to right).  This uses Apple's Vision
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

private struct Fragment {
    let text: String
    let box: CGRect // normalised to the image, origin at the bottom left
}

private let fragments: [Fragment] = observations.compactMap { observation in
    guard let candidate = observation.topCandidates(1).first else { return nil }
    let text = candidate.string.trimmingCharacters(in: .whitespaces)
    return text.isEmpty ? nil : Fragment(text: text, box: observation.boundingBox)
}

// Two boxes share a row when they overlap vertically by more than half the
// height of the shorter one.
private func sameRow(_ first: CGRect, _ second: CGRect) -> Bool {
    let overlap = min(first.maxY, second.maxY) - max(first.minY, second.minY)
    return overlap > 0.5 * min(first.height, second.height)
}

// Walk from top to bottom. Each fragment is compared with the first one in the
// current row, so a slanted run of boxes cannot chain separate rows together.
private var rows: [[Fragment]] = []
for fragment in fragments.sorted(by: { $0.box.midY > $1.box.midY }) {
    if let anchor = rows.last?.first, sameRow(anchor.box, fragment.box) {
        rows[rows.count - 1].append(fragment)
    } else {
        rows.append([fragment])
    }
}

// A gap wider than this many line heights is treated as a column break.
private let columnGapInLineHeights: CGFloat = 1.5

// Join a row with spaces, or tabs across wide gaps so tables paste into
// columns. Boxes are normalised per axis, so compare them in pixels.
private func joinRow(_ row: [Fragment]) -> String {
    let sorted = row.sorted { $0.box.minX < $1.box.minX }
    var line = sorted[0].text
    for (previous, next) in zip(sorted, sorted.dropFirst()) {
        let gap = (next.box.minX - previous.box.maxX) * CGFloat(image.width)
        let height = max(previous.box.height, next.box.height) * CGFloat(image.height)
        line += gap > columnGapInLineHeights * height ? "\t" : " "
        line += next.text
    }
    return line
}

writeOut(rows.map(joinRow).joined(separator: "\n"))
