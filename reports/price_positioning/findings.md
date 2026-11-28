# Price positioning & segment banding - findings

Phan tich duoc thuc hien tren 163/178 model co gia niem yet (`price_status == official_listed`) trong `canonical_models.csv`.

## Findings

1. Phan phoi gia niem yet lech phai ro ret: trung vi 409tr, trung binh 511tr cao hon trung vi do bi keo boi cac model dat tien, do lech chuan 405tr, trai dai tu 69tr den 2.70ty - vi vay cac band gia duoc chot theo nguong tuyet doi (nghin/trieu/ty VND) thay vi tu phan vi de giu y nghia thi truong.
2. Dai gia pho bien nhat la `150-300tr` voi 44 model (27% tong so xe co gia niem yet), cho thay phan lon danh muc tap trung o phan khuc tam trung thay vi hai dau.
3. Theo displacement_band, nhom `750-1000cc` dong nhat voi 56 model (31%), phan anh trong tam san pham la xe pho thong/tam trung hon la sieu mo to dung tich lon.
4. Bang dinh vi segment x price_band cho thay phan tach ro giua cac phan khuc: `cruiser` co gia trung vi cao nhat (677tr), trong khi `dual_sport` thap nhat (92tr) - chenh lech 7.4 lan giua hai dau phan khuc.
5. Kiem dinh Kruskal-Wallis tren 8 phan khuc co du du lieu (adventure (n=28), classic (n=10), cruiser (n=26), naked (n=37), retro (n=5), scrambler (n=11), sport (n=26), touring (n=17)) cho H=18.83, df=7, p=8.75e-03 - khac biet gia giua cac phan khuc co y nghia thong ke (nguong 0.05), xac nhan segment_main la bien co gia tri phan tan gia manh va nen duoc dung lam truc dinh vi chinh.

## Ghi chu phuong phap

- `price_band` (6 muc, thu tu): <150tr, 150-300tr, 300-500tr, 500-800tr, 800tr-1.5ty, >1.5ty. Chi gan cho model co `price_status == official_listed`; model `on_request` de trong.
- `displacement_band` (6 muc, thu tu): <300cc, 300-500cc, 500-750cc, 750-1000cc, 1000-1200cc, >1200cc. Gan cho moi model co `displacement_cc`, khong phu thuoc trang thai gia.
- `segment_main` dung truc tiep cot `category`; cac category co duoi 5 model trong tap co gia (dual_sport, supermoto, sport_touring - 1 model moi loai) duoc gop vao nhom `khac` de bang dinh vi/heatmap khong co o chi dua tren 1 quan sat. Nhom `khac` bi loai khoi kiem dinh Kruskal-Wallis vi n qua nho.

## Bang dinh vi (so model / gia trung vi)

```
price_band       <150tr   150-300tr   300-500tr  500-800tr 800tr-1.5ty      >1.5ty
segment_main                                                                      
cruiser       1 / 135tr   9 / 183tr   2 / 407tr  3 / 677tr  11 / 950tr        0 / 
touring            0 /    2 / 276tr   6 / 369tr  1 / 589tr  6 / 1.34ty  2 / 2.45ty
adventure     2 / 114tr   8 / 180tr   6 / 445tr  9 / 639tr   3 / 859tr        0 / 
classic       1 / 129tr   1 / 190tr   4 / 402tr  4 / 608tr        0 /         0 / 
sport          4 / 86tr   8 / 247tr   2 / 412tr  6 / 620tr   5 / 945tr  1 / 1.88ty
naked         4 / 119tr  11 / 239tr  13 / 445tr  8 / 715tr  1 / 1.27ty        0 / 
scrambler      2 / 78tr   4 / 227tr   2 / 409tr  3 / 620tr        0 /         0 / 
retro         3 / 125tr   1 / 233tr   1 / 352tr       0 /         0 /         0 / 
khac           2 / 92tr        0 /         0 /   1 / 535tr        0 /         0 / 
```
