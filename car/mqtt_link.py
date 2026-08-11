"""Koprulenme karti (ArabaGumuluKontrolKodu/KopruEsp/servo.ino) ile MQTT
uzerinden haberlesme.

Suruş komutlari (SN####, diferansiyel, sinyal, farlar) ilgili topic'lere
yayinlanir; AnaBeyin'den (motor karti) ESP-NOW ile gelip servo kart
tarafindan MQTT'ye kopruleyen geri bildirim ve enkoder sayaclari da
buradan dinlenir. paho-mqtt'nin kendi ag dongusu (loop_start) ayri bir
is parcaciginda calisir; gelen mesajlar bu is parcacigindan Qt sinyaliyle
ana is parcacigina guvenle iletilir (PyQt sinyal-slot mekanizmasi thread
sinirlari arasinda otomatik kuyruklanir)."""

import paho.mqtt.client as mqtt
from qgis.PyQt.QtCore import QObject, pyqtSignal

from car.config import CarConfig


class MqttLink(QObject):
    connection_changed = pyqtSignal(bool, str)
    feedback_received = pyqtSignal(str, str)  # alan adi, deger (ör. "mod", "otonom")
    encoder_received = pyqtSignal(str, int)  # "sol"/"sag", sayac

    def __init__(self, config=None, parent=None):
        super().__init__(parent)
        self.cfg = config or CarConfig()
        self._client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="ogaca-arayuz")
        self._client.on_connect = self._on_connect
        self._client.on_disconnect = self._on_disconnect
        self._client.on_message = self._on_message
        self._client.reconnect_delay_set(min_delay=1, max_delay=10)

    def start(self):
        try:
            self._client.connect_async(self.cfg.MQTT_BROKER_IP, self.cfg.MQTT_BROKER_PORT, keepalive=10)
        except (OSError, ValueError) as exc:
            self.connection_changed.emit(False, f"MQTT baglanamadi: {exc}")
            return
        self._client.loop_start()

    def stop(self):
        self._client.loop_stop()
        self._client.disconnect()

    # --- Komut gonderme ---

    def publish_drive_command(self, command_str):
        self._client.publish(self.cfg.TOPIC_SURUS, command_str)

    def publish_differential(self, enabled):
        self._client.publish(self.cfg.TOPIC_DIFERANSIYEL, "1" if enabled else "0")

    def publish_signal(self, direction):
        """direction: 'sol' / 'sag' / 'kapali'"""
        self._client.publish(self.cfg.TOPIC_SINYAL, direction)

    def publish_headlights(self, on):
        self._client.publish(self.cfg.TOPIC_FARLAR, "1" if on else "0")

    # --- paho-mqtt geri cagirimlari (ag is parcacigindan calisir) ---

    def _on_connect(self, client, userdata, connect_flags, reason_code, properties):
        if reason_code.is_failure:
            self.connection_changed.emit(False, f"MQTT baglanti reddedildi: {reason_code}")
            return

        self.connection_changed.emit(True, f"MQTT baglantisi kuruldu ({self.cfg.MQTT_BROKER_IP}).")
        cfg = self.cfg
        for topic in (
            cfg.TOPIC_GB_MOD, cfg.TOPIC_GB_HIZ_SOL, cfg.TOPIC_GB_HIZ_SAG,
            cfg.TOPIC_GB_SON_KOMUT, cfg.TOPIC_GB_DIFERANSIYEL,
            cfg.TOPIC_GB_SINYAL, cfg.TOPIC_GB_FARLAR,
            cfg.TOPIC_SOL_ENCODER, cfg.TOPIC_SAG_ENCODER, cfg.TOPIC_YANIT,
        ):
            client.subscribe(topic)

    def _on_disconnect(self, client, userdata, disconnect_flags, reason_code, properties):
        self.connection_changed.emit(False, f"MQTT baglantisi kesildi: {reason_code}")

    def _on_message(self, client, userdata, msg):
        payload = msg.payload.decode(errors="replace").strip()
        cfg = self.cfg

        field_by_topic = {
            cfg.TOPIC_GB_MOD: "mod",
            cfg.TOPIC_GB_HIZ_SOL: "hiz_sol",
            cfg.TOPIC_GB_HIZ_SAG: "hiz_sag",
            cfg.TOPIC_GB_SON_KOMUT: "son_komut_ms",
            cfg.TOPIC_GB_DIFERANSIYEL: "diferansiyel",
            cfg.TOPIC_GB_SINYAL: "sinyal",
            cfg.TOPIC_GB_FARLAR: "farlar",
        }
        field = field_by_topic.get(msg.topic)
        if field is not None:
            self.feedback_received.emit(field, payload)
        elif msg.topic == cfg.TOPIC_SOL_ENCODER:
            self.encoder_received.emit("sol", int(payload or 0))
        elif msg.topic == cfg.TOPIC_SAG_ENCODER:
            self.encoder_received.emit("sag", int(payload or 0))
