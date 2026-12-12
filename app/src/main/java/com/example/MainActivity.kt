package com.example

import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.activity.viewModels
import com.example.ui.Zip2ApkApp
import com.example.ui.Zip2ApkViewModel

class MainActivity : ComponentActivity() {

    private val viewModel: Zip2ApkViewModel by viewModels()

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        enableEdgeToEdge()
        setContent {
            Zip2ApkApp(viewModel = viewModel)
        }
    }
}
