package com.kraken.aitrader.ui

import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import com.kraken.aitrader.data.TradingRepository
import com.kraken.aitrader.model.*
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.launch

data class DashboardState(
    val isLoading: Boolean = true,
    val isConnected: Boolean = false,
    val error: String? = null,
    val balance: Double = 0.0,
    val position: Position? = null,
    val dailyPnl: DailyPnl? = null,
    val apiCost: ApiCost? = null,
    val stats: TradeStats? = null,
    val recentTrades: List<Trade> = emptyList(),
    val claudeLogs: List<ClaudeLog> = emptyList(),
    val lastUpdate: Long = 0
)

class DashboardViewModel(
    private val repository: TradingRepository
) : ViewModel() {

    private val _state = MutableStateFlow(DashboardState())
    val state: StateFlow<DashboardState> = _state.asStateFlow()

    private var autoRefresh = true

    init {
        startAutoRefresh()
    }

    fun refresh() {
        viewModelScope.launch {
            _state.value = _state.value.copy(isLoading = true, error = null)

            // Fetch status
            repository.getStatus().fold(
                onSuccess = { status ->
                    _state.value = _state.value.copy(
                        isConnected = true,
                        balance = status.balance,
                        position = status.position,
                        dailyPnl = status.dailyPnl,
                        apiCost = status.apiCost,
                        isLoading = false,
                        lastUpdate = System.currentTimeMillis()
                    )
                },
                onFailure = { e ->
                    _state.value = _state.value.copy(
                        isConnected = false,
                        isLoading = false,
                        error = "Connection failed: ${e.message}"
                    )
                }
            )

            // Fetch stats
            repository.getStats().onSuccess { stats ->
                _state.value = _state.value.copy(stats = stats)
            }

            // Fetch recent trades
            repository.getTrades(10).onSuccess { trades ->
                _state.value = _state.value.copy(recentTrades = trades)
            }

            // Fetch Claude logs
            repository.getClaudeLogs(5).onSuccess { logs ->
                _state.value = _state.value.copy(claudeLogs = logs)
            }
        }
    }

    fun closePosition() {
        viewModelScope.launch {
            val pair = _state.value.position?.pair ?: return@launch
            repository.closePosition(pair).fold(
                onSuccess = { refresh() },
                onFailure = { e ->
                    _state.value = _state.value.copy(
                        error = "Failed to close: ${e.message}"
                    )
                }
            )
        }
    }

    fun cancelOrders() {
        viewModelScope.launch {
            repository.cancelOrders().fold(
                onSuccess = { result ->
                    _state.value = _state.value.copy(
                        error = "Cancelled ${result.cancelled} orders"
                    )
                    refresh()
                },
                onFailure = { e ->
                    _state.value = _state.value.copy(
                        error = "Cancel failed: ${e.message}"
                    )
                }
            )
        }
    }

    private fun startAutoRefresh() {
        viewModelScope.launch {
            while (autoRefresh) {
                refresh()
                delay(10_000) // Refresh every 10 seconds
            }
        }
    }

    override fun onCleared() {
        autoRefresh = false
        super.onCleared()
    }
}
