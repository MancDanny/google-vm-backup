package com.kraken.aitrader.data

import com.kraken.aitrader.model.*
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import okhttp3.OkHttpClient
import okhttp3.logging.HttpLoggingInterceptor
import retrofit2.Retrofit
import retrofit2.converter.gson.GsonConverterFactory
import java.util.concurrent.TimeUnit

class TradingRepository(baseUrl: String) {

    private val api: TradingApiService

    init {
        val logging = HttpLoggingInterceptor().apply {
            level = HttpLoggingInterceptor.Level.BASIC
        }

        val client = OkHttpClient.Builder()
            .addInterceptor(logging)
            .connectTimeout(15, TimeUnit.SECONDS)
            .readTimeout(15, TimeUnit.SECONDS)
            .build()

        val retrofit = Retrofit.Builder()
            .baseUrl(baseUrl)
            .client(client)
            .addConverterFactory(GsonConverterFactory.create())
            .build()

        api = retrofit.create(TradingApiService::class.java)
    }

    suspend fun getStatus(): Result<BotStatus> = safeCall { api.getStatus() }

    suspend fun getTrades(limit: Int = 20): Result<List<Trade>> =
        safeCall { api.getTrades(limit) }

    suspend fun getStats(): Result<TradeStats> = safeCall { api.getStats() }

    suspend fun getClaudeLogs(limit: Int = 10): Result<List<ClaudeLog>> =
        safeCall { api.getClaudeLogs(limit) }

    suspend fun getPrices(pair: String, tf: String = "15m"): Result<PriceData> =
        safeCall { api.getPrices(pair.replace("/", "-"), tf) }

    suspend fun closePosition(pair: String): Result<ActionResult> =
        safeCall { api.closePosition(mapOf("pair" to pair)) }

    suspend fun cancelOrders(): Result<ActionResult> =
        safeCall { api.cancelOrders() }

    private suspend fun <T> safeCall(call: suspend () -> T): Result<T> {
        return withContext(Dispatchers.IO) {
            try {
                Result.success(call())
            } catch (e: Exception) {
                Result.failure(e)
            }
        }
    }
}
