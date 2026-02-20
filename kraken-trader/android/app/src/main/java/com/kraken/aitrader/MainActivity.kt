package com.kraken.aitrader

import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.material3.darkColorScheme
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import com.kraken.aitrader.data.TradingRepository
import com.kraken.aitrader.ui.*

class MainActivity : ComponentActivity() {

    // TODO: Move to settings / DataStore
    private val serverUrl = "http://YOUR_VM_IP:8080/"

    private lateinit var repository: TradingRepository
    private lateinit var viewModel: DashboardViewModel

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)

        repository = TradingRepository(serverUrl)
        viewModel = DashboardViewModel(repository)

        setContent {
            MaterialTheme(
                colorScheme = darkColorScheme(
                    primary = KrakenPurple,
                    background = KrakenDark,
                    surface = KrakenSurface,
                    onBackground = Color.White,
                    onSurface = Color.White,
                )
            ) {
                Surface(
                    modifier = Modifier.fillMaxSize(),
                    color = KrakenDark
                ) {
                    val state by viewModel.state.collectAsState()

                    DashboardScreen(
                        state = state,
                        onAction = { action ->
                            when (action) {
                                DashboardAction.Refresh -> viewModel.refresh()
                                DashboardAction.ClosePosition -> viewModel.closePosition()
                                DashboardAction.CancelOrders -> viewModel.cancelOrders()
                                DashboardAction.OpenSettings -> {
                                    // TODO: Navigate to settings screen
                                }
                            }
                        }
                    )
                }
            }
        }
    }
}
