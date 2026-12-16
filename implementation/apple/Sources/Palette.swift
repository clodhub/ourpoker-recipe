import SwiftUI

enum Palette {
    private static let look = ThemeTokens.current
    private static let cards = CardStyle().palette
    private static let panel = colourOver(look.colour.surface.default, look.colour.surface.base)
    private static let error = colourOver(look.colour.status.error, panel)
    static let gold = Color(look.colour.action.primary)
    static let table = Color(look.colour.surface.base)
    static let surface = Color(panel)
    static let text = Color(look.colour.text.primary)
    static let muted = Color(look.colour.text.muted)
    static let onPrimary = Color(look.colour.action.onPrimary)
    static let onError = Color(moreReadable(ThemeColour(rgba: 0xffffffff), ThemeColour(rgba: 0x000000ff), error))
    static let cardFace = Color(cards.paper)
    static let cardRed = Color(cards.paperAccent)
    static let ink = Color(cards.paperText)
    static let feltEdge = Color(tableColours(look).tableEdge)
    static let danger = Color(error)
    static let good = Color(look.colour.status.success)
}

extension View {
    func recipeLabel() -> some View {
        padding(.horizontal, 4).padding(.vertical, 1).background(Palette.surface, in: Capsule())
    }
}
