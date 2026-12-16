import SwiftUI

// Both rooms wear the design's look (the installed theme provider). A scene picture added to the
// Art folder (scene-<room>-back.jpg, scene-<room>-front.png) is drawn behind and in front; the recipe ships none.

// Artwork from the bundle's Art folder (a folder reference, so the directory survives), or nil when
// the file is absent. Cached: the table asks for the same pictures on every frame.
enum Art {
    private static var cache: [String: UIImage?] = [:]

    static func image(_ name: String, ext: String = "png") -> UIImage? {
        if let hit = cache[name] { return hit }
        let url = Bundle.main.url(forResource: name, withExtension: ext, subdirectory: "Art")
        let img = url.flatMap { UIImage(contentsOfFile: $0.path) }
        cache[name] = img
        return img
    }

    // The card art the card-graphics component asks for by file name ("card-back-casino.png").
    static func cardImage(_ file: String) -> UIImage? {
        let name = (file as NSString).deletingPathExtension, ext = (file as NSString).pathExtension
        return image(name, ext: ext.isEmpty ? "png" : ext)
    }
}

enum SceneCrop {
    static func anchor(room: String, size: CGSize, portraitAnchor: CGFloat, onMac: Bool) -> CGFloat {
        onMac && room == "home" && size.width > size.height ? 0 : portraitAnchor
    }

    static var onMac: Bool {
        #if targetEnvironment(macCatalyst)
        true
        #else
        ProcessInfo.processInfo.isiOSAppOnMac
        #endif
    }
}

struct RoomLook {
    let id: String
    let theme: ThemeTokens
    let anchor: CGFloat
    let fronts: [SceneFront]
    var felt: Color { Color(tableColours(theme).table) }

    var scene: BackgroundScene {
        BackgroundScene(id: id, back: Art.image("scene-\(id)-back", ext: "jpg"), front: Art.image("scene-\(id)-front"), anchor: Double(anchor), fronts: fronts, glyphs: "♠♥♦♣")
    }
}

private let looks: [String: RoomLook] = [
    "casino": RoomLook(id: "casino", theme: .current, anchor: 0.5, fronts: [SceneFront(at: "br", h: 0.68, maxW: 1)]),
    "home": RoomLook(id: "home", theme: .current, anchor: 1, fronts: [SceneFront(at: "br", h: 0.6, maxW: 1)]),
]

func themeFor(_ roomId: String?) -> RoomLook { looks[roomId ?? ""] ?? looks["casino"]! }

struct PokerBackground: View {
    var theme: RoomLook = themeFor(nil)
    // Figures are for the home, lobby and standings screens; the table shows only the picture behind.
    var figures = true

    var body: some View {
        try! AnimatedBackgroundView(tokens: theme.theme, scene: theme.scene, figures: figures)
    }
}

// The artwork name a card looks for ("card-back-<room>.png"): set by the room being shown.
extension EnvironmentValues {
    var cardTheme: String {
        get { cardStyle.artTheme }
        set { cardStyle.artTheme = newValue }
    }
}

// The styles every screen reads from the environment: the controls' and the cards' look and the chips'.
extension View {
    func pokerStyles() -> some View {
        let theme = ThemeTokens.current
        let settings = CardSettings(backStyle: BackStyle(rawValue: ApplicationSettings.cardBack) ?? .stripes)
        let cards = try! CardStyle(settings: settings, colours: theme, artTheme: "casino", image: { Art.cardImage($0) }, rankLabel: { "TJQKA".contains($0) ? L("rank_\($0)") : String($0) })
        return self.controlsTheme(theme).cardStyle(cards).chipStyle(ChipStyle())
    }
}
