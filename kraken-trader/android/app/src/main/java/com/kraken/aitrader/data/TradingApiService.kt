package com.kraken.aitrader.data

import com.kraken.aitrader.model.*
import retrofit2.http.*

interface TradingApiService {

    @GET("api/status")
    suspend fun getStatus(): BotStatus

    @GET("api/trades")
    suspend fun getTrades(@Query("limit") limit: Int = 20): List<Trade>

    @GET("api/stats")
    suspend fun getStats(): TradeStats

    @GET("api/claude-logs")
    suspend fun getClaudeLogs(@Query("limit") limit: Int = 10): List<ClaudeLog>

    @GET("api/prices/{pair}")
    suspend fun getPrices(
        @Path("pair") pair: String,
        @Query("tf") timeframe: String = "15m",
        @Query("limit") limit: Int = 50
    ): PriceData

    @POST("api/close")
    suspend fun closePosition(@Body body: Map<String, String>): ActionResult

    @POST("api/cancel-orders")
    suspend fun cancelOrders(): ActionResult
}
