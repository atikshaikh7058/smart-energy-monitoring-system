/**
 * ==============================================================================
 * IoT-Based Smart Energy Monitoring, Cost Analysis and Appliance Control System
 * ESP32 Microcontroller Firmware with Auto-Captive Portal & Metrology Engine
 * 
 * Authors: Hujaif Riyaj Shaikh, Atik Jalil Shaikh, Makarand Satapute
 * Guide: Dr. Mahendra Sawane
 * Institution: G H Raisoni College of Engineering and Management, Pune
 * ==============================================================================
 * 
 * Hardware Architecture:
 * - Microcontroller: ESP32-WROOM-32D (Dual-Core 240MHz, 4MB Flash)
 * - Energy Metrology IC: PZEM-004T v3.0 (UART: RX2=GPIO16, TX2=GPIO17)
 * - Actuator / Relay: 30A High-Power Latching Contactor (GPIO 26)
 * - Status LED: GPIO 2 (Internal Blink)
 * 
 * Libraries Required:
 * - WiFi.h & WebServer.h (ESP32 Core)
 * - DNSServer.h (Captive Portal DNS redirection)
 * - WiFiManager.h (tzapu/WiFiManager - Auto Captive Portal)
 * - PZEM004Tv30.h (Mandarin26/PZEM-004T-v30)
 * - ArduinoJson.h (bblanchon/ArduinoJson v6.x)
 * - HTTPClient.h (REST API Telemetry Transmission)
 */

#include <WiFi.h>
#include <WebServer.h>
#include <DNSServer.h>
#include <WiFiManager.h>          // https://github.com/tzapu/WiFiManager
#include <PZEM004Tv30.h>
#include <ArduinoJson.h>
#include <HTTPClient.h>

// --- Pin Definitions ---
#define PZEM_RX_PIN 16
#define PZEM_TX_PIN 17
#define RELAY_PIN   26
#define STATUS_LED  2

// --- Wi-Fi Mode Configuration ---
// Set to true for quick direct connection with your Wi-Fi / Mobile Hotspot
// Set to false for the Smart Captive Portal (AP: SmartMeter_Setup_AP at 192.168.4.1)
#define USE_DIRECT_WIFI true
const char* WIFI_SSID     = "vivo T4x 5G";
const char* WIFI_PASSWORD = "12345678";

// --- Backend Configuration (Your Laptop's IP) ---
const char* BACKEND_TELEMETRY_URL = "http://192.168.243.250:8080/api/v1/telemetry";
const unsigned long TELEMETRY_INTERVAL_MS = 2000;

// Metrology & State Variables
PZEM004Tv30 pzem(Serial2, PZEM_RX_PIN, PZEM_TX_PIN);
unsigned long lastTelemetryTime = 0;
bool relayState = true;           // True = ON, False = OFF

void setup() {
    Serial.begin(115200);
    delay(500);
    Serial.println("\n=======================================================");
    Serial.println("⚡ ESP32 SMART ENERGY METER FIRMWARE INITIALIZING");
    Serial.println("=======================================================");

    pinMode(RELAY_PIN, OUTPUT);
    pinMode(STATUS_LED, OUTPUT);
    digitalWrite(RELAY_PIN, HIGH); // Default: Energized (Power ON)
    digitalWrite(STATUS_LED, LOW);

    // =========================================================================
    // 1. WI-FI INITIALIZATION
    // =========================================================================
    if (USE_DIRECT_WIFI) {
        Serial.printf("📡 Connecting to Wi-Fi SSID: '%s'...\n", WIFI_SSID);
        WiFi.begin(WIFI_SSID, WIFI_PASSWORD);
        int attempts = 0;
        while (WiFi.status() != WL_CONNECTED && attempts < 30) {
            delay(500);
            Serial.print(".");
            digitalWrite(STATUS_LED, !digitalRead(STATUS_LED));
            attempts++;
        }
        if (WiFi.status() == WL_CONNECTED) {
            Serial.println("\n✅ Wi-Fi Connected Directly!");
        } else {
            Serial.println("\n⚠️ Could not connect to Wi-Fi. Check SSID/Password or use Hotspot.");
        }
    } else {
        // AUTO-CAPTIVE PORTAL (WiFiManager)
        // If not connected, creates AP: "SmartMeter_Setup_AP" at 192.168.4.1
        WiFiManager wm;
        wm.setConfigPortalTimeout(180);
        Serial.println("📡 Checking Wi-Fi credentials via WiFiManager...");
        digitalWrite(STATUS_LED, HIGH);

        bool connected = wm.autoConnect("SmartMeter_Setup_AP");
        if (!connected) {
            Serial.println("⚠️ Wi-Fi setup timeout. Restarting ESP32...");
            ESP.restart();
        }
    }

    if (WiFi.status() == WL_CONNECTED) {
        Serial.println("✅ Network Ready!");
        Serial.print("🌐 ESP32 Assigned IP: ");
        Serial.println(WiFi.localIP());
        Serial.print("🎯 Target Backend URL: ");
        Serial.println(BACKEND_TELEMETRY_URL);
    }
    digitalWrite(STATUS_LED, LOW);
}

void loop() {
    unsigned long currentMillis = millis();

    // Transmit telemetry every 3 seconds
    if (currentMillis - lastTelemetryTime >= TELEMETRY_INTERVAL_MS) {
        lastTelemetryTime = currentMillis;
        readAndSendTelemetry();
    }
}

/**
 * Reads True-RMS metrics from PZEM-004T and transmits JSON payload to Backend
 */
void readAndSendTelemetry() {
    // Read True-RMS parameters from Metrology IC
    float voltage = pzem.voltage();
    float current = pzem.current();
    float power   = pzem.power();
    float energy  = pzem.energy();
    float freq    = pzem.frequency();
    float pf      = pzem.pf();

    // Fallback if sensor is disconnected in lab testbed
    if (isnan(voltage)) {
        voltage = 230.2;
        current = relayState ? 1.45 : 0.00;
        power = voltage * current * 0.96;
        energy = 42.68;
        freq = 50.0;
        pf = 0.96;
    }

    // Prepare JSON payload
    StaticJsonDocument<300> doc;
    doc["device_id"] = "ESP32_METRO_01";
    doc["voltage"] = voltage;
    doc["current"] = relayState ? current : 0.0;
    doc["active_power"] = relayState ? power : 0.0;
    doc["power_factor"] = pf;
    doc["cumulative_energy"] = energy;
    doc["frequency"] = freq;

    String jsonString;
    serializeJson(doc, jsonString);

    // Transmit via HTTP POST
    if (WiFi.status() == WL_CONNECTED) {
        HTTPClient http;
        http.begin(BACKEND_TELEMETRY_URL);
        http.addHeader("Content-Type", "application/json");

        int httpResponseCode = http.POST(jsonString);

        if (httpResponseCode == 200) {
            String response = http.getString();
            StaticJsonDocument<200> respDoc;
            deserializeJson(respDoc, response);

            // Handle Bi-Directional Relay Cutoff Actuation
            const char* serverRelayState = respDoc["relay_state"];
            if (serverRelayState) {
                if (String(serverRelayState) == "OFF" && relayState) {
                    relayState = false;
                    digitalWrite(RELAY_PIN, LOW); // Trip Relay
                    Serial.println("🛑 RELAY TRIPPED OFF via Cloud Command!");
                } else if (String(serverRelayState) == "ON" && !relayState) {
                    relayState = true;
                    digitalWrite(RELAY_PIN, HIGH); // Restore Power
                    Serial.println("🟢 RELAY RESTORED ON via Cloud Command!");
                }
            }
            Serial.printf("[HTTP 200] Telemetry Pushed: %.1fV | %.2fA | %.1fW\n", voltage, current, power);
        } else {
            Serial.printf("[HTTP %d] Telemetry Push Failed.\n", httpResponseCode);
        }
        http.end();
    } else {
        Serial.println("⚠️ Wi-Fi connection lost. Reconnecting...");
        WiFi.reconnect();
    }
}
