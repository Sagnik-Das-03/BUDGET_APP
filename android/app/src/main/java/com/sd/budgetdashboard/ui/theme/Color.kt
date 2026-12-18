package com.sd.budgetdashboard.ui.theme

import androidx.compose.material3.darkColorScheme
import androidx.compose.material3.lightColorScheme
import androidx.compose.ui.graphics.Color

// The web app's palette (frontend/src/index.css), so the phone app and the
// dashboard it serves look like one product.
val BrandBlue = Color(0xFF155DFC)
val RunningLight = Color(0xFF008300)
val RunningDark = Color(0xFF34C759)

val LightColors = lightColorScheme(
    primary = Color(0xFF2A78D6), onPrimary = Color.White,
    primaryContainer = Color(0xFFEAF1FB), onPrimaryContainer = Color(0xFF17427A),
    secondaryContainer = Color(0xFFEAF1FB), onSecondaryContainer = Color(0xFF17427A),
    background = Color(0xFFF9F9F7), onBackground = Color(0xFF0B0B0B),
    surface = Color(0xFFFCFCFB), onSurface = Color(0xFF0B0B0B),
    surfaceVariant = Color(0xFFF0EFEA), onSurfaceVariant = Color(0xFF6B6A64),
    surfaceContainerHigh = Color(0xFFFCFCFB),
    outline = Color(0xFFC9C8C0), outlineVariant = Color(0xFFE1E0D9),
    error = Color(0xFFC93635), onError = Color.White,
    errorContainer = Color(0xFFFCEBEB), onErrorContainer = Color(0xFF8A1F1E),
)

val DarkColors = darkColorScheme(
    primary = Color(0xFF5B9DE0), onPrimary = Color(0xFF0B0B0B),
    primaryContainer = Color(0xFF1E2C3D), onPrimaryContainer = Color(0xFFBCD8F7),
    secondaryContainer = Color(0xFF1E2C3D), onSecondaryContainer = Color(0xFFBCD8F7),
    background = Color(0xFF131211), onBackground = Color(0xFFF2F1EE),
    surface = Color(0xFF1C1B19), onSurface = Color(0xFFF2F1EE),
    surfaceVariant = Color(0xFF262523), onSurfaceVariant = Color(0xFFA3A199),
    surfaceContainerHigh = Color(0xFF262523),
    outline = Color(0xFF4A4845), outlineVariant = Color(0xFF31302D),
    error = Color(0xFFF2716F), onError = Color(0xFF0B0B0B),
    errorContainer = Color(0xFF3A1D1C), onErrorContainer = Color(0xFFF9C2C1),
)
