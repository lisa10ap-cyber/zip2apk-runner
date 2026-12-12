package com.zip2apk.sample

import android.app.Activity
import android.graphics.Color
import android.os.Bundle
import android.view.Gravity
import android.widget.LinearLayout
import android.widget.TextView

class MainActivity : Activity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        val container = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            gravity = Gravity.CENTER
            setBackgroundColor(Color.parseColor("#0A0D10"))
            setPadding(48, 48, 48, 48)
        }
        val title = TextView(this).apply {
            text = "Hello from ZIP2APK!"
            textSize = 24f
            setTextColor(Color.parseColor("#10A358"))
        }
        val subtitle = TextView(this).apply {
            text = "Compiled automatically from ZIP to Debug APK."
            textSize = 15f
            setTextColor(Color.parseColor("#94A3B8"))
            setPadding(0, 20, 0, 0)
        }
        container.addView(title)
        container.addView(subtitle)
        setContentView(container)
    }
}
