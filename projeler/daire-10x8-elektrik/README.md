# 10 x 8 m daire elektrik tesisatı

Ön çizimdir; uygulamadan önce yetkili elektrik mühendisi onayı gerekir.

![Önizleme](onizleme.png)

## Dosyalar

| Dosya | İçerik |
| --- | --- |
| `elektrik_ciz.lsp` | Açık AutoCAD çizimine yalnız elektrik nesnelerini ekler (komut: `ELEKCIZ`) |
| `elektrik_katmanlari.dxf` | Yalnız `ELEKTRIK` ve `ELEKTRIK-HAT` katmanları (0,0 noktasına eklenir) |
| `daire_elektrik.dxf` | Kontrol için referans plan + elektrik. Plan verilen ölçülerden yeniden kuruldu |
| `uret.py` | Dosyaları reponun `elec` araçlarıyla yeniden üretir |

AutoCAD'de: `APPLOAD` ile `elektrik_ciz.lsp` dosyasını yükleyin, `ELEKCIZ` yazın.
Çizim birimi metre, planın sol alt dış köşesi 0,0 olmalı. Komut mevcut katmanların
varlığını tekrar çalışma engeli yapmaz; projenin `ELEKCIZ_10X8_` önekli blokları ve ayrı
`ELEKCIZ_10X8_MARKER` işaretçisi ikinci çalışmayı engeller. Aynı sembolleri kullanan başka
projelerle isim çarpışmaz. Hedef çizimdeki genel `ELEC_*` blokları yeniden kullanılmaz.
Tek `U` ile geri alınır. **Henüz gerçek AutoCAD'de denenmedi.**

Yeniden üretmek için repo kökünde:

```bash
python projeler/daire-10x8-elektrik/uret.py
```

`uret.py`, metre çizim için `units="m"` ve `scale=0.05` kullanır; `_mm` config
alanları içinde milimetre olarak saklanır. Elektrik-only çıktı referans planın
nesnelerini ve artık kullanılmayan katman kayıtlarını temizler. AutoLISP Unicode
metinleri, AutoLISP'in çift ters bölü escape kuralıyla yazılır.

## Elemanlar (29 sembol)

| Eleman | Adet |
| --- | --- |
| Tavan aydınlatma | 5 |
| Anahtar (h = 1,10 m) | 5 |
| Topraklı priz (tekli 14, ikili 2) | 16 |
| TV prizi | 1 |
| Sigorta panosu | 1 |
| Zil butonu | 1 |

Prizler: salon 4, yatak odası 3 (yatak başında iki ikili + karşıda bir tekli),
mutfak tezgahı 4, ocak 1, buzdolabı 1, banyo 2, antre 1.

## Devreler

D1 aydınlatma, D2 salon prizleri, D3 yatak odası + antre prizleri, D4 mutfak tezgah
prizleri, D5 ocak, D6 buzdolabı, D7 banyo prizleri. Devre hatları renkli ve sürekli,
anahtar - armatür kumanda hatları kesiklidir.

## Varsayımlar

- Yatak başı batı duvarında; salonda TV batı duvarında.
- Mutfakta L tezgah (kuzey + doğu), eviye pencere altında, ocak ve buzdolabı doğu duvarında.
- Banyoda duş kuzeydoğu köşede, lavabo kuzey duvarında; iki priz güney duvarında.
- Banyo anahtarı ıslak hacim nedeniyle antre tarafındadır.
- Kapı açılış yönü: menteşe yakın köşede, ana kapıda kol batıda.

## Kapsam dışı

- Kablo kesiti, sigorta değeri, yük cetveli ve tek hat şeması (güç ve uzunluk verisi yok).
- TV anten hattı ve zil hattı.
- Priz yükseklikleri.
- Topraklama ve pano iç detayı.
- Semboller çizim sembolüdür; IEC 60617 uygunluk iddiası yoktur.
