// Writes the sample PDF that StoreScreenshotsUITests opens for the App Store
// screenshots: a made-up garden report, written for the purpose, so no real
// person's or publisher's document appears on the store page.
//
// Run on the Mac before capture-store-screenshots.sh:
//   bash platform/ios/scripts/fetch-store-photos.sh
//   swift platform/ios/scripts/make-store-sample.swift [output.pdf]
// The photos are free to use (CC0 and public domain); fetch-store-photos.sh
// names their sources.
// The default output is /tmp/pop-store-sample/Garden Report 2026.pdf, the path
// the tests read, and "Garden Report Scan.pdf" beside it. The Simulator can read the Mac's /tmp.

import CoreGraphics
import CoreText
import Foundation
import ImageIO

let output =
    CommandLine.arguments.count > 1
    ? CommandLine.arguments[1] : "/tmp/pop-store-sample/Garden Report 2026.pdf"

// US Letter, with one-inch margins.
let pageWidth: CGFloat = 612
let pageHeight: CGFloat = 792
let margin: CGFloat = 72
let textWidth = pageWidth - 2 * margin

let green = CGColor(red: 0.18, green: 0.45, blue: 0.29, alpha: 1)
let lightGreen = CGColor(red: 0.62, green: 0.80, blue: 0.62, alpha: 1)
let ink = CGColor(red: 0.12, green: 0.12, blue: 0.12, alpha: 1)
let grey = CGColor(red: 0.42, green: 0.42, blue: 0.42, alpha: 1)
let rule = CGColor(red: 0.82, green: 0.82, blue: 0.82, alpha: 1)

func font(_ name: String, _ size: CGFloat) -> CTFont { CTFontCreateWithName(name as CFString, size, nil) }

let bodyFont = font("Charter-Roman", 11.5)
let boldBody = font("Charter-Bold", 11.5)
let headingFont = font("AvenirNext-DemiBold", 17)
let titleFont = font("AvenirNext-Bold", 30)
let subtitleFont = font("AvenirNext-Regular", 14)
let smallFont = font("AvenirNext-Regular", 9)
let smallBold = font("AvenirNext-DemiBold", 9.5)

func text(_ string: String, _ font: CTFont, _ color: CGColor = ink, lineSpacing: CGFloat = 3,
          after: CGFloat = 0, indent: CGFloat = 0, headIndent: CGFloat = 0) -> NSAttributedString {
    let values: [CGFloat] = [lineSpacing, after, indent, headIndent]
    let specs: [CTParagraphStyleSpecifier] = [.lineSpacingAdjustment, .paragraphSpacing, .firstLineHeadIndent, .headIndent]
    let style = values.withUnsafeBufferPointer { pointer in
        let settings = specs.indices.map { index in
            CTParagraphStyleSetting(
                spec: specs[index], valueSize: MemoryLayout<CGFloat>.size, value: pointer.baseAddress! + index)
        }
        return CTParagraphStyleCreate(settings, settings.count)
    }
    return NSAttributedString(
        string: string,
        attributes: [
            NSAttributedString.Key(kCTFontAttributeName as String): font,
            NSAttributedString.Key(kCTForegroundColorAttributeName as String): color,
            NSAttributedString.Key(kCTParagraphStyleAttributeName as String): style,
        ])
}

/// Draws text in a column starting at `top` (distance from the page's top) and
/// returns the new top below it.
@discardableResult
func draw(_ string: NSAttributedString, in context: CGContext, top: CGFloat, x: CGFloat = margin,
          width: CGFloat = textWidth) -> CGFloat {
    let setter = CTFramesetterCreateWithAttributedString(string)
    let size = CTFramesetterSuggestFrameSizeWithConstraints(
        setter, CFRange(location: 0, length: 0), nil, CGSize(width: width, height: .greatestFiniteMagnitude), nil)
    let height = ceil(size.height)
    let rect = CGRect(x: x, y: pageHeight - top - height, width: width, height: height)
    let frame = CTFramesetterCreateFrame(setter, CFRange(location: 0, length: 0), CGPath(rect: rect, transform: nil), nil)
    CTFrameDraw(frame, context)
    return top + height
}

func paragraph(_ string: String, _ context: CGContext, _ top: CGFloat) -> CGFloat {
    draw(text(string, bodyFont, after: 0), in: context, top: top) + 10
}

func heading(_ string: String, _ context: CGContext, _ top: CGFloat) -> CGFloat {
    draw(text(string, headingFont, green), in: context, top: top + 8) + 8
}

func bullets(_ items: [String], _ context: CGContext, _ top: CGFloat) -> CGFloat {
    var y = top
    for item in items {
        y = draw(text("•  " + item, bodyFont, indent: 0, headIndent: 10), in: context, top: y) + 5
    }
    return y + 5
}

func footer(_ page: Int, _ context: CGContext) {
    context.setStrokeColor(rule)
    context.setLineWidth(0.75)
    context.move(to: CGPoint(x: margin, y: 54))
    context.addLine(to: CGPoint(x: pageWidth - margin, y: 54))
    context.strokePath()
    draw(text("Riverbend Community Garden · 2026 Season Report", smallFont, grey), in: context,
         top: pageHeight - 50, width: 300)
    draw(text("\(page)", smallFont, grey), in: context, top: pageHeight - 50, x: pageWidth - margin - 20, width: 20)
}

/// A horizontal bar chart; returns the new top.
func barChart(title: String, unit: String, rows: [(String, Double)], _ context: CGContext, _ top: CGFloat) -> CGFloat {
    var y = draw(text(title, smallBold, ink), in: context, top: top) + 8
    let labelWidth: CGFloat = 110
    let barMax = textWidth - labelWidth - 50
    let largest = rows.map(\.1).max() ?? 1
    for (label, value) in rows {
        draw(text(label, smallFont, ink), in: context, top: y + 2, width: labelWidth - 8)
        let width = barMax * CGFloat(value / largest)
        context.setFillColor(green)
        context.fill(CGRect(x: margin + labelWidth, y: pageHeight - y - 15, width: width, height: 15))
        let amount = value.rounded() == value ? String(Int(value)) : String(format: "%.1f", value)
        draw(text("\(amount) \(unit)", smallFont, grey), in: context, top: y + 2,
             x: margin + labelWidth + width + 6, width: 60)
        y += 22
    }
    return y + 10
}

/// A table with a shaded header row; returns the new top.
func table(_ header: [String], _ rows: [[String]], widths: [CGFloat], _ context: CGContext, _ top: CGFloat) -> CGFloat {
    var y = top
    let rowHeight: CGFloat = 22
    context.setFillColor(lightGreen)
    context.fill(CGRect(x: margin, y: pageHeight - y - rowHeight, width: textWidth, height: rowHeight))
    func row(_ cells: [String], _ cellFont: CTFont) {
        var x = margin + 6
        for (cell, width) in zip(cells, widths) {
            draw(text(cell, cellFont, ink), in: context, top: y + 5, x: x, width: width - 8)
            x += width
        }
        y += rowHeight
        context.setStrokeColor(rule)
        context.setLineWidth(0.5)
        context.move(to: CGPoint(x: margin, y: pageHeight - y))
        context.addLine(to: CGPoint(x: pageWidth - margin, y: pageHeight - y))
        context.strokePath()
    }
    row(header, smallBold)
    for cells in rows { row(cells, smallFont) }
    return y + 14
}

/// Draws a photo from /tmp/pop-store-sample/photos, cropped to fill the
/// rectangle, with rounded corners and an optional caption; returns the new top.
func photo(_ name: String, height: CGFloat, caption: String?, focusY: CGFloat = 0.5,
           _ context: CGContext, _ top: CGFloat) -> CGFloat {
    let path = "/tmp/pop-store-sample/photos/\(name)"
    guard let source = CGImageSourceCreateWithURL(URL(fileURLWithPath: path) as CFURL, nil),
          let image = CGImageSourceCreateImageAtIndex(source, 0, nil)
    else { fatalError("Missing \(path): run scripts/fetch-store-photos.sh first") }
    let rect = CGRect(x: margin, y: pageHeight - top - height, width: textWidth, height: height)
    // Scale to fill the rectangle and crop the rest, keeping `focusY` of the
    // photo's height in view.
    let scale = max(rect.width / CGFloat(image.width), rect.height / CGFloat(image.height))
    let drawn = CGSize(width: CGFloat(image.width) * scale, height: CGFloat(image.height) * scale)
    let spareY = drawn.height - rect.height
    let target = CGRect(x: rect.midX - drawn.width / 2, y: rect.minY - spareY * (1 - focusY),
                        width: drawn.width, height: drawn.height)
    context.saveGState()
    context.addPath(CGPath(roundedRect: rect, cornerWidth: 8, cornerHeight: 8, transform: nil))
    context.clip()
    context.interpolationQuality = .high
    context.draw(image, in: target)
    context.restoreGState()
    var y = top + height
    if let caption {
        y = draw(text(caption, smallFont, grey), in: context, top: y + 6)
    }
    return y + 14
}

// MARK: The pages

let pages: [(CGContext, Int) -> Void] = [
    { c, n in
        c.setFillColor(green)
        c.fill(CGRect(x: 0, y: pageHeight - 10, width: pageWidth, height: 10))
        var y = draw(text("2026 Season Report", titleFont, green), in: c, top: 80)
        y = draw(text("Riverbend Community Garden", subtitleFont, grey), in: c, top: y + 4) + 18
        y = photo("harvest.jpg", height: 210, caption: nil, focusY: 0.55, c, y)
        y = paragraph(
            "Riverbend had its busiest season since the garden opened. Forty-two households tended plots, the new rain tanks carried us through a dry July, and the harvest table gave away more vegetables than in any year before. This report sums up what we grew, what we learned and what we plan for next spring.",
            c, y)
        y = heading("Highlights", c, y)
        _ = bullets(
            [
                "1,240 kilograms of vegetables and fruit harvested, up 18% on last year.",
                "Three rain tanks now hold 9,000 litres and supplied half of the summer watering.",
                "Thirty-one volunteers gave 860 hours to shared beds, paths and the tool shed.",
                "The Saturday harvest table fed families from the Elm Street food pantry every week from June to October.",
            ], c, y)
        footer(n, c)
    },
    { c, n in
        var y = heading("Harvest by Crop", c, 72)
        y = paragraph(
            "Tomatoes led the harvest again, followed by squash and potatoes. The apple trees by the gate gave their first real crop since they were planted four years ago.",
            c, y)
        y = barChart(
            title: "Kilograms harvested, May to October 2026", unit: "kg",
            rows: [
                ("Tomatoes", 310), ("Squash and courgettes", 245), ("Potatoes", 190), ("Beans", 140),
                ("Leafy greens", 125), ("Apples", 120), ("Herbs", 60), ("Other", 50),
            ], c, y)
        y = photo(
            "tomatoes.jpg", height: 190, caption: "Tomatoes, peppers and okra from the shared beds in August.",
            focusY: 0.35, c, y)
        y = heading("What Worked", c, y)
        _ = paragraph(
            "Mulching paid off. Beds covered with straw or wood chips needed about a third less water and far less weeding than bare ones. The shared tomato bed, grown from seed saved last autumn, gave the largest crop of the year.",
            c, y)
        footer(n, c)
    },
    { c, n in
        var y = heading("Planting Calendar", c, 72)
        y = paragraph(
            "Most beds followed the calendar below. Early greens went in under fleece in March, and the warm crops waited until the last frost in the second week of May. Planting the beans in two rounds kept the harvest table supplied well into September.",
            c, y)
        y = table(
            ["Crop", "Sown or planted", "First harvest", "Notes"],
            [
                ["Leafy greens", "March, under fleece", "Late April", "Cut again every two weeks"],
                ["Potatoes", "Early April", "July", "Earthed up twice"],
                ["Beans", "May and late June", "Mid July", "Two rounds kept them coming"],
                ["Tomatoes", "Mid May", "Late July", "Staked, side shoots removed"],
                ["Squash", "Late May", "August", "Mulched with straw"],
                ["Herbs", "April", "June", "Basil under cover"],
                ["Garlic", "October", "Next July", "Planted for 2027"],
            ], widths: [96, 112, 88, 172], c, y)
        y = heading("What We Would Change", c, y)
        y = paragraph(
            "Slugs took most of the first lettuce sowing, and the squash bed ran short of space by August. Next year the early greens move to the raised beds by the shed, and squash gets the corner plot by the fence, where it can spread.",
            c, y)
        y = heading("Seed Library", c, y)
        _ = paragraph(
            "The seed library now holds eleven varieties that do well in our soil, from a yellow cherry tomato to a climbing bean that shrugged off the dry July. Plot holders may take two packets each in spring and are asked to bring seed back in the autumn.",
            c, y)
        footer(n, c)
    },
    { c, n in
        var y = heading("Water and Soil", c, 72)
        y = paragraph(
            "July brought only eleven millimetres of rain, a third of the usual amount. The rain tanks, filled by the spring storms, held enough for every shared bed until the second week of August. After that we watered from the mains in the early morning only, when less is lost to the sun.",
            c, y)
        y = barChart(
            title: "Rainfall at the garden, in millimetres", unit: "mm",
            rows: [("April", 58), ("May", 64), ("June", 41), ("July", 11), ("August", 27), ("September", 52)], c, y)
        y = paragraph(
            "Soil tests in March showed most plots low in organic matter. Each plot received two barrows of compost from the garden's own bays, and the autumn tests found the soil darker and holding water longer. The compost bays took in about four tonnes of kitchen and garden waste over the year.",
            c, y)
        y = heading("Compost Rota", c, y)
        _ = paragraph(
            "Turning the bays every two weeks kept them warm and free of smells. The rota on the shed door worked well, and we will keep it, with two people a week instead of one.",
            c, y)
        footer(n, c)
    },
    { c, n in
        var y = heading("Volunteers", c, 72)
        y = paragraph(
            "Volunteers kept the shared beds, the paths and the tool shed in good order. Work days on the first Saturday of each month drew between eight and twenty people, and the school gardening club looked after the herb spiral from April to July.",
            c, y)
        y = table(
            ["Task", "Hours", "People"],
            [
                ["Shared beds", "320", "18"], ["Harvest table", "190", "12"], ["Paths and fences", "140", "9"],
                ["Compost", "110", "7"], ["Tool shed", "60", "4"], ["Seed library", "40", "3"],
            ], widths: [240, 114, 114], c, y)
        y = heading("Plans for 2027", c, y)
        y = bullets(
            [
                "Build a fourth rain tank on the shed roof before March.",
                "Add two raised beds with wide paths, so that gardeners who use a wheelchair can reach them.",
                "Start a winter workshop on saving seed, open to all plot holders.",
                "Keep the Saturday harvest table and run it into November if the weather allows.",
            ], c, y)
        y = heading("Thank You", c, y)
        _ = paragraph(
            "Thank you to every plot holder, volunteer and neighbour who helped this year. The garden is open to visitors every Saturday morning, and new plot holders can join the waiting list at the shed.",
            c, y)
        footer(n, c)
    },
]

// MARK: Writing the file

let url = URL(fileURLWithPath: output)
try FileManager.default.createDirectory(at: url.deletingLastPathComponent(), withIntermediateDirectories: true)
var box = CGRect(x: 0, y: 0, width: pageWidth, height: pageHeight)
let info: [CFString: Any] = [
    kCGPDFContextTitle: "2026 Season Report",
    kCGPDFContextAuthor: "Riverbend Community Garden",
    kCGPDFContextCreator: "PlainOpenPDF store sample",
]
guard let context = CGContext(url as CFURL, mediaBox: &box, info as CFDictionary) else {
    fatalError("Could not write \(output)")
}
for (index, page) in pages.enumerated() {
    context.beginPDFPage(nil)
    page(context, index + 1)
    context.endPDFPage()
}
context.closePDF()
print("Wrote \(output), \(pages.count) pages")

// MARK: The scan

// A scanned copy of the first page, an image with no text in it, beside the
// report, for the review video's text recognition step.
let scale: CGFloat = 200 / 72
guard
    let bitmap = CGContext(
        data: nil, width: Int(pageWidth * scale), height: Int(pageHeight * scale), bitsPerComponent: 8,
        bytesPerRow: 0, space: CGColorSpaceCreateDeviceGray(), bitmapInfo: CGImageAlphaInfo.none.rawValue)
else { fatalError("Could not draw the scan") }
bitmap.setFillColor(gray: 0.97, alpha: 1)
bitmap.fill(CGRect(x: 0, y: 0, width: CGFloat(bitmap.width), height: CGFloat(bitmap.height)))
bitmap.scaleBy(x: scale, y: scale)
pages[0](bitmap, 1)
guard let scanImage = bitmap.makeImage() else { fatalError("Could not draw the scan") }
let scanURL = url.deletingLastPathComponent().appendingPathComponent("Garden Report Scan.pdf")
guard let scan = CGContext(scanURL as CFURL, mediaBox: &box, nil) else {
    fatalError("Could not write \(scanURL.path)")
}
scan.beginPDFPage(nil)
scan.draw(scanImage, in: box)
scan.endPDFPage()
scan.closePDF()
print("Wrote \(scanURL.path), 1 page")
