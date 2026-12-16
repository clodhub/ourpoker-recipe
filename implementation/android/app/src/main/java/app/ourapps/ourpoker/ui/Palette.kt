package app.ourapps.ourpoker.ui

import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.unit.dp
import com.clodhub.cards.cardColours
import androidx.compose.material3.MaterialTheme
import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.padding

private val cards = cardColours(app.ourapps.ourpoker.appTheme)
val CardFace = Color(cards.paper)
val CardRed = Color(cards.paperAccent)
val Ink = Color(cards.paperText)
val Good = Color(app.ourapps.ourpoker.appTheme.colour.status.success)
val PanelShape = RoundedCornerShape(16.dp)

@Composable
fun Modifier.recipeLabel(): Modifier = clip(RoundedCornerShape(4.dp))
    .background(MaterialTheme.colorScheme.surface).padding(horizontal = 4.dp, vertical = 1.dp)
