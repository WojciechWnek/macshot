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
// Language correction rewrites code ("__init__", "->", "{}") into prose.
request.usesLanguageCorrection = false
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

// Vision reports no whitespace beyond single spaces, so indentation, aligned
// columns and blank lines are rebuilt from where the text sits in the image.

// Cyrillic and Greek letters Vision sometimes returns for identical-looking
// Latin ones.
private let lookalikes: [Character: Character] = [
    "А": "A", "В": "B", "Е": "E", "К": "K", "М": "M", "Н": "H", "О": "O",
    "Р": "P", "С": "C", "Т": "T", "Х": "X", "а": "a", "е": "e", "о": "o",
    "р": "p", "с": "c", "у": "y", "х": "x", "і": "i", "ѕ": "s", "ј": "j",
    "Α": "A", "Β": "B", "Ε": "E", "Ο": "O", "Ρ": "P", "Τ": "T", "ο": "o",
]

// Replace lookalikes only in a word that also has Latin letters, so real
// Cyrillic and Greek words are left alone.
private func repairLookalikes(_ word: Substring) -> String {
    guard word.contains(where: { $0.isASCII && $0.isLetter }) else { return String(word) }
    return String(word.map { lookalikes[$0] ?? $0 })
}

private struct Word {
    let text: String
    let x: CGFloat // left edge in pixels
    let width: CGFloat? // nil when the word has no box of its own
}

private struct Fragment {
    let words: [Word]
    let box: CGRect // normalised to the image, origin at the bottom left
    let length: Int
}

private let imageWidth = CGFloat(image.width)
private let imageHeight = CGFloat(image.height)

private let fragments: [Fragment] = observations.compactMap { observation in
    guard let candidate = observation.topCandidates(1).first else { return nil }
    let string = candidate.string
    var x = observation.boundingBox.minX * imageWidth
    var previousBox: CGRect?
    let words: [Word] = string.split(separator: " ").map { word in
        // A word without a box of its own keeps the previous position.
        var width: CGFloat?
        if let box = try? candidate.boundingBox(for: word.startIndex..<word.endIndex)?.boundingBox,
           box != previousBox {
            previousBox = box
            x = box.minX * imageWidth
            width = box.width * imageWidth
        }
        return Word(text: repairLookalikes(word), x: x, width: width)
    }
    guard !words.isEmpty else { return nil }
    return Fragment(words: words, box: observation.boundingBox, length: string.count)
}

if fragments.isEmpty {
    exit(0)
}

// The width of one character: exact for monospaced text such as code, and an
// average otherwise. It is the median over all characters. Short fragments are
// skipped when possible, because box padding inflates their width the most.
private func characterWidth(_ fragments: [Fragment]) -> CGFloat {
    let long = fragments.filter { $0.length >= 6 }
    let samples = (long.isEmpty ? fragments : long)
        .map { (width: $0.box.width * imageWidth / CGFloat($0.length), weight: $0.length) }
        .sorted { $0.width < $1.width }
    var remaining = samples.reduce(0) { $0 + $1.weight } / 2
    for sample in samples {
        remaining -= sample.weight
        if remaining <= 0 { return max(sample.width, 1) }
    }
    return 1
}

private let charWidth = characterWidth(fragments)
private let leftEdge = fragments.map { $0.box.minX * imageWidth }.min() ?? 0

private func median(_ values: [CGFloat]) -> CGFloat {
    let sorted = values.sorted()
    return sorted.isEmpty ? 0 : sorted[(sorted.count - 1) / 2]
}

// How far a set of per-character widths typically strays from its median, as a
// fraction of it.
private func spread(_ widths: [CGFloat]) -> CGFloat {
    let middle = median(widths)
    return median(widths.map { abs($0 - middle) / middle })
}

// In a fixed-width font, words and lines all have nearly the same width per
// character. Ordinary fonts vary more. The limit was chosen from rendered samples
// of both. With too few samples the text is treated as an ordinary font.
private let fixedWidthLimit: CGFloat = 0.058

private func looksFixedWidth(_ fragments: [Fragment]) -> Bool {
    let lineWidths = fragments.filter { $0.length >= 6 }
        .map { $0.box.width * imageWidth / CGFloat($0.length) }
    let wordWidths = fragments.flatMap { $0.words }.compactMap { word -> CGFloat? in
        guard let width = word.width, word.text.count >= 4 else { return nil }
        return width / CGFloat(word.text.count)
    }
    guard lineWidths.count >= 2, wordWidths.count >= 4 else { return false }
    return spread(lineWidths) + spread(wordWidths) < fixedWidthLimit
}

private let isFixedWidth = looksFixedWidth(fragments)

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

// Lay a row's words out on the character grid. Separately detected pieces are
// always spaced by position. Words within one piece get extra spaces only in
// fixed-width text, where character positions are predictable.
private func layOut(_ row: [Fragment]) -> String {
    let pieces = row.sorted { $0.box.minX < $1.box.minX }
    let firstX = pieces[0].words[0].x
    let indent = max(0, Int(((firstX - leftEdge) / charWidth).rounded()))
    var line = String(repeating: " ", count: indent)
    // Spacing is measured from the latest word with its own position. Vision
    // sometimes gives several adjoining words the same box.
    var anchor = (x: firstX, column: indent)
    for (pieceIndex, piece) in pieces.enumerated() {
        for (wordIndex, word) in piece.words.enumerated() {
            if pieceIndex > 0 || wordIndex > 0 {
                var spaces = 1
                if isFixedWidth || wordIndex == 0 {
                    let measured = (word.x - anchor.x) / charWidth
                        - CGFloat(line.count - anchor.column)
                    // Round up only from .6, so jitter does not double a space.
                    spaces = max(1, Int((measured + 0.4).rounded(.down)))
                }
                line += String(repeating: " ", count: spaces)
            }
            if word.x > anchor.x {
                anchor = (x: word.x, column: line.count)
            }
            line += word.text
        }
    }
    return line
}

// A vertical step of two or more line pitches means blank lines in between. The
// pitch is capped by the text height in case most lines are spaced apart.
private let centres = rows.map { (1 - $0[0].box.midY) * imageHeight }
private let steps = zip(centres.dropFirst(), centres).map { $0 - $1 }
private let textHeight = median(fragments.map { $0.box.height * imageHeight })
private let linePitch = max(min(median(steps), 1.5 * textHeight), 1)

private var lines = [layOut(rows[0])]
for (row, step) in zip(rows.dropFirst(), steps) {
    let blankLines = max(0, Int((step / linePitch).rounded()) - 1)
    lines += Array(repeating: "", count: blankLines)
    lines.append(layOut(row))
}

writeOut(lines.joined(separator: "\n"))
