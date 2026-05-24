import os
import glob
import io
import base64
import pandas as pd
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from core.state import AppState


class ConfirmacionController:

    def get_title(self):
        return "Confirmación"

    def get_carpeta(self) -> str:
        return AppState.shared_text or ""

    def get_csv_path(self) -> str:
        if AppState.clasificacion_csv:
            return AppState.clasificacion_csv
        return self._buscar_csv_reciente()

    def _buscar_csv_reciente(self) -> str:
        carpeta = self.get_carpeta()
        if not carpeta:
            return ""
        resultados = os.path.join(carpeta, "resultados_fits")
        if not os.path.exists(resultados):
            return ""
        archivos = glob.glob(
            os.path.join(resultados, "resultados_fits_*.csv"))
        if not archivos:
            return ""
        return max(archivos, key=os.path.getmtime)

    def cargar_csv(self) -> pd.DataFrame | None:
        path = self.get_csv_path()
        if not path or not os.path.exists(path):
            return None
        try:
            headers = pd.read_csv(path, nrows=0)
            # SOLO CAMBIO: combinar fecha y hora si existen
            df = pd.read_csv(path)
            
            if 'fecha' in df.columns and 'hora' in df.columns:
                df['fecha'] = pd.to_datetime(
                    df['fecha'].astype(str) + ' ' + df['hora'].astype(str),
                    errors='coerce'
                )
            elif 'fecha' in df.columns:
                df['fecha'] = pd.to_datetime(df['fecha'], errors='coerce')
                
            return df
        except Exception as e:
            print(f"Error al cargar CSV: {e}")
            return None

    def calcular_estadisticas(self, df: pd.DataFrame) -> dict:
        total         = len(df)
        buenas        = len(df[df['categoria'].str.lower() == 'buenas'])
        malas         = len(df[df['categoria'].str.lower().isin(
                                ['malas', 'borrosas'])])
        sin_estrellas = len(df[df['categoria'].str.lower() == 'sin_estrellas'])
        return {
            'total': total, 'buenas': buenas,
            'malas': malas, 'sin_estrellas': sin_estrellas,
        }

    def calcular_tiempos(self, df: pd.DataFrame) -> dict:
        result = {
            'global_start': 'No disponible',
            'global_end':   'No disponible',
            'global_total': '0s',
            'good_start':   'No disponible',
            'good_end':     'No disponible',
            'good_total':   '0s',
        }
        try:
            # SOLO CAMBIO: ahora 'fecha' ya es datetime con hora incluida
            if 'fecha' in df.columns:
                valid = df['fecha'].dropna()
                if len(valid) > 0:
                    result['global_start'] = valid.min().strftime(
                        '%Y-%m-%d %H:%M:%S')
                    result['global_end']   = valid.max().strftime(
                        '%Y-%m-%d %H:%M:%S')

                if 'tiempo_exp' in df.columns:
                    df['tiempo_exp'] = pd.to_numeric(
                        df['tiempo_exp'], errors='coerce')
                    total_s = df['tiempo_exp'].sum()
                    result['global_total'] = self._fmt_time(total_s)

                    buenas_df = df[df['categoria'].str.lower() == 'buenas']
                    if len(buenas_df) > 0:
                        bv = buenas_df['fecha'].dropna()
                        if len(bv) > 0:
                            result['good_start'] = bv.min().strftime(
                                '%Y-%m-%d %H:%M:%S')
                            result['good_end']   = bv.max().strftime(
                                '%Y-%m-%d %H:%M:%S')
                        good_s = buenas_df['tiempo_exp'].sum()
                        result['good_total'] = self._fmt_time(good_s)
        except Exception as e:
            print(f"Error calculando tiempos: {e}")
        return result

    def _fmt_time(self, seconds: float) -> str:
        h, r = divmod(seconds, 3600)
        m, s = divmod(r, 60)
        if h > 0:
            return f"{int(h)}h {int(m)}m {int(s)}s"
        return f"{int(m)}m {int(s)}s"

    def generar_pie_chart(self, buenas: int, malas: int,
                          sin_estrellas: int) -> str | None:
        total = buenas + malas + sin_estrellas
        if total == 0:
            return None
        try:
            fig, ax = plt.subplots(figsize=(7, 5), dpi=90)
            ax.pie(
                [buenas, malas, sin_estrellas],
                labels=["Buenas", "Malas", "Sin estrellas"],
                colors=['#4CAF50', '#F44336', '#FFC107'],
                explode=(0.05, 0, 0),
                autopct='%1.1f%%',
                shadow=True,
                startangle=140,
            )
            ax.set_title('Distribución por Categoría', pad=16)
            return self._fig_to_b64(fig)
        except Exception as e:
            print(f"Error pie chart: {e}")
            return None

    def generar_bar_chart(self, df: pd.DataFrame) -> str | None:
        if df is None or 'tiempo_exp' not in df.columns:
            return None
        try:
            df['tiempo_exp'] = pd.to_numeric(
                df['tiempo_exp'], errors='coerce')
            total_min  = df['tiempo_exp'].sum() / 60
            buenas_min = df[df['categoria'].str.lower() == 'buenas'][
                'tiempo_exp'].sum() / 60

            fig, ax = plt.subplots(figsize=(5, 4), dpi=90)
            bars = ax.bar(
                ['Tiempo Total', 'Tiempo Buenas'],
                [total_min, buenas_min],
                color=['#2196F3', '#4CAF50'],
            )
            ax.set_ylabel('Minutos')
            ax.set_title('Comparación de Tiempos de Exposición')
            for bar in bars:
                h = bar.get_height()
                ax.text(bar.get_x() + bar.get_width() / 2, h,
                        f'{h:.1f} min', ha='center', va='bottom')
            return self._fig_to_b64(fig)
        except Exception as e:
            print(f"Error bar chart: {e}")
            return None

    def _fig_to_b64(self, fig) -> str:
        buf = io.BytesIO()
        fig.savefig(buf, format='png', bbox_inches='tight', dpi=90)
        plt.close(fig)
        buf.seek(0)
        return base64.b64encode(buf.read()).decode('utf-8')

    def texto_pie_stats(self, stats: dict) -> str:
        t = stats['total']
        if t == 0:
            return ""
        b  = stats['buenas']
        m  = stats['malas']
        se = stats['sin_estrellas']
        return (
            f"Total: {t} imágenes  |  "
            f"Buenas: {b} ({b/t*100:.1f}%)  |  "
            f"Malas: {m} ({m/t*100:.1f}%)  |  "
            f"Sin estrellas: {se} ({se/t*100:.1f}%)"
        )

    def texto_bar_stats(self, df: pd.DataFrame) -> str:
        if df is None or 'tiempo_exp' not in df.columns:
            return ""
        try:
            df['tiempo_exp'] = pd.to_numeric(
                df['tiempo_exp'], errors='coerce')
            total_s  = df['tiempo_exp'].sum()
            buenas_s = df[df['categoria'].str.lower() == 'buenas'][
                'tiempo_exp'].sum()
            pct = (buenas_s / total_s * 100) if total_s > 0 else 0
            return (
                f"Tiempo total: {self._fmt_time(total_s)} "
                f"({total_s/60:.1f} min)  |  "
                f"Tiempo buenas: {self._fmt_time(buenas_s)} "
                f"({buenas_s/60:.1f} min)  |  "
                f"Tiempo útil: {pct:.1f}%"
            )
        except Exception:
            return ""