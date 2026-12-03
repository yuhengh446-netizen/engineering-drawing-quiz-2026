#ifndef LIBRARY_HPP
#define LIBRARY_HPP
#include <opencv2/opencv.hpp>
#include <iostream>
#include <vector>
#include <string>
#include <windows.h>
using namespace cv;
using namespace std;

string ReadIniString(const string &file, const string &section, const string &key, const string &defaultValue);
void WriteIniString(const string &file, const string &section, const string &key, const string &value);
/**
 * @brief 图像处理类
 * @param Ori 原始图像
 * @param Gray 灰度图像
 * @param Blur 高斯模糊图像
 * @param Canny Canny边缘检测图像
 * @param Dil 膨胀后的图像
 * @param Warp 透视变换后的图像
 * @param Topic_All 去掉标题栏，只保留的题目区域的图像
 * @param imgResize 图像缩放
 * @param imgCrop 图像剪裁
 */
class imgprocess
{
public:
    Mat Ori, Gray, Blur, Canny, Dil, Warp; //图像预处理
    Mat Topic_All;                         //去掉标题栏，只保留的题目区域的图像
    //Topic imgTopic;                                       //分割后的小题区域
    Mat imgResize, imgCrop; //图像缩放和剪裁
};
/**
 * @brief 小题类
 * @param originalImage 小题的完整图像
 * @param Warp_new 矫正后的小题图像(新增按小题批改程序需要)
 * @param Main 主视图
 * @param Top 俯视图
 * @param Left 左视图
 */
class Topic
{
public:
    Mat originalImage; // 小题的完整图像
    Mat Warp_new;      // 矫正后的小题图像(新增按小题批改程序需要)
    Mat Main;          // 主视图
    Mat Top;           // 俯视图
    Mat Left;          // 左视图
};
/**
 * @brief 整张图像类，包含多个小题
 * @param small_Image 包含 2 或 4 个小题,samall_Image[0]为第一个小题
 */
class WholeImage
{
public:
    vector<Topic> small_Image; // 包含 2 或 4 个小题
};
Mat stackImages(vector<vector<Mat>> imgArray, float scale);
void preprocessImage(imgprocess &example, int threshold1, int threshold2); /*************new function有用到（main函数用） */
vector<Point> getcountours(imgprocess &example);                           /*************new function有用到（main函数用） */
void Draw_Point(imgprocess &example, vector<Point> Corners);
vector<Point> reorder(vector<Point> Corners);                                                 /*************new function有用到（Views_Divide_Wrap函数用） */
void getwarp(imgprocess &example, vector<Point> NewCorners, int Topic_num, float w, float h); /*************new function有用到（main函数用） */
void Draw_Mid_line(Mat &img);
void Divide_Formwork(imgprocess &formwork, WholeImage &imgWhole_formwork, int topic_num);
Point findIntersection(const Point &p1, const Point &p2, const Point &p3, const Point &p4); /*************new function有用到（Hough_Borders_Corners_new和Views_Divide_Wrap函数用） */
void Divide(imgprocess &example, WholeImage &imgWhole, int topic_num);
void Classify_Views(WholeImage &imgWhole, int small_Image_idx, int view_num, vector<Point> &flag1, vector<Point> &flag2);
Mat Match_cut(const Mat img, const Mat temp, int mode);
void Subtract_Excess(Mat formwork, Mat sample, vector<vector<Point>> &contours_excess); /*************new function有用到（main函数用） */
void Subtract_Lack(Mat formwork, Mat sample, vector<vector<Point>> &contours_lack);     /*************new function有用到（main函数用） */

Mat Remove_AuxiliaryLines(const Mat &img); /*************new function有用到（mergeLines函数用） */
/* --------------------------------------------------------new function---------------------------------------------------------------------*/
void Classify_Views_new(WholeImage &imgWhole, int small_Image_idx, int view_num,
                        vector<Point2i> &flag_Main, vector<Point2i> &flag_Left, vector<Point2i> &flag_Top);
void getSample_Views(Topic &sample_new, WholeImage &formworkWhole, int Topic_index_new, int View_num);
void Hough_Borders_Corners_new(
    const vector<Vec4i> &Lines,
    const int &horizontal_lines_num,
    const int &vertical_lines_num,
    vector<Vec4i> &topH_Lines,
    vector<Vec4i> &topV_Lines,
    vector<vector<Point2f>> &intersections);
void Divide_Wrap_Formwork_new(imgprocess &formwork, WholeImage &imgWhole_formwork, const int &topic_num);
bool isScannedDocument(const Mat &input);
bool DetectFrameLines(const vector<Vec4i> &lines, int imgWidth, int imgHeight);
bool Wrap_Sample_new(Topic &sample, const int &topic_num); //2026-1-8 DMY修改

void Orb_Match_WholeTopic_new(Mat img1, Mat img2);
void FAST_Corner_Detection_Section_new(Mat img);
/**
 * @brief 用于存储线段的属性
 * @param line 线段的端点坐标 (x1, y1, x2, y2)
 * @param angle 线段的角度（以弧度为单位）
 * @param length 线段的长度
 * @param used 标记该线段是否已被合并
 */
struct LineProperties
{
    Vec4i line;
    double angle;
    double length; //2026-1-6新增长度属性，用于排序
    bool used;
};
double perpendicularDistance(const Point &p, const Vec4i &line);
vector<Vec4i> mergeLines(const vector<Vec4i> &lines, double angle_threshold_deg, double distance_threshold, double gap_threshold); //2026-1-6修改，注：所有调用该函数的地方都要修改一下
void showSmoothedHistogramWithAxes(const Mat &img);                                                                                //2026-1-9 DMY新增函数，用于显示平滑直方图

Mat findOptimalThreshold(const Mat &img, int &optimalThreshold);                           //2026-1-9 DMY新增函数，用于自适应寻找二值化阈值
Mat Views_Divide_Wrap(const Mat &img_views, const Mat &temp_views, int &optimalThreshold); //2026-1-9 DMY修改
Mat Views_Divide_Wrap_Twice(const Mat &img_views, const Mat &temp_views, const int &optimalThreshold);

bool findIntersection_new(const cv::Point2f &p1, const cv::Point2f &p2,
                          const cv::Point2f &p3, const cv::Point2f &p4,
                          cv::Point2f &intersectionPoint);
bool isPointOnSegment(const cv::Point2f &p, const cv::Point2f &segStart, const cv::Point2f &segEnd);
bool findExtendedIntersection(const cv::Point2f &p1, const cv::Point2f &p2,
                              const cv::Point2f &p3, const cv::Point2f &p4,
                              float extensionLength,
                              cv::Point2f &intersectionPoint, cv::Mat &debugImage);
Mat get_correct_result(const Mat &sample_views, const Mat &temp_views, int &sample_evaluate_area, int &temp_blue_area);
int Subtract_Excess_new(const Mat &formwork, const Mat &sample, vector<vector<Point>> &contours_excess);
int Subtract_Lack_new(const Mat &formwork, const Mat &sample, vector<vector<Point>> &contours_lack);
Mat concat(const Mat &img1, const Mat &img2, const Mat &img3, int padding);
/* --------------------------------------------------------new function---------------------------------------------------------------------*/
#endif